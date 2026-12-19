# ruff: noqa: E501
"""Offline orchestration for the single deterministic ``dist/site`` tree."""

from __future__ import annotations

import hashlib
import html
import json
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from time import monotonic

from bgm_side_b import __version__
from bgm_side_b.build.changelog import (
    ChangelogDocument,
    ChangelogError,
    ChangelogItem,
    ChangelogRelease,
    ChangelogSection,
    group_releases_for_settings,
    load_changelog,
)
from bgm_side_b.build.cover_preview import (
    COVER_PREVIEW_RULE,
    ORIGINAL_COVER_PATH,
    CoverTints,
    cover_preview_bytes,
    cover_preview_path,
    cover_preview_rule_id,
)
from bgm_side_b.build.errors import BuildBlocked, BuildError
from bgm_side_b.build.fingerprint import (
    BuildState,
    DirtySet,
    assign_fingerprints,
    derive_dirty_set,
    fingerprint,
    read_build_state,
    shared_fingerprint,
)
from bgm_side_b.build.site_art import COAST, MARK
from bgm_side_b.build.site_manifests import (
    offline_manifest_bytes,
    pwa_shell_manifest,
    service_worker_bytes,
)
from bgm_side_b.build.site_paths import (
    APP_ASSETS,
    ARCHIVE_INDEX,
    ARCHIVE_PAGE,
    PWA_SOURCE_PATHS,
    ROOT_PAGE,
    SERVICE_WORKER,
    SETTINGS_PAGE,
    SHELL_MANIFEST,
    SHELL_STATIC_PATHS,
    app_asset_path,
    original_cover_path,
    quarter_paths,
    year_catalog_path,
)
from bgm_side_b.build.site_projection import (
    PROJECTION_VERSION,
    ArchiveFacts,
    ArchiveFactsReader,
    ArchiveIndexProjection,
    ProjectionError,
    QuarterProjection,
    SubjectProjection,
    YearCatalogProjection,
    json_bytes,
    project_archive_index,
    project_quarter,
    project_year,
)
from bgm_side_b.build.site_validation import (
    ArtifactIdentity,
    quarter_items,
    validate_dirty_artifacts,
    validate_full_site,
    validate_plan,
    validate_quarter_package,
    validate_scoped_site,
)
from bgm_side_b.build.writer import (
    ArtifactPlan,
    ArtifactSpec,
    BuildBlockedError,
    IncrementalSiteWriter,
    PatchResult,
    SiteWriteError,
)
from bgm_side_b.config import TagRules
from bgm_side_b.database import Database
from bgm_side_b.domain import Quarter
from bgm_side_b.progress import NullProgressReporter, ProgressReporter

_SEASONS = {"01": "冬", "04": "春", "07": "夏", "10": "秋"}
_THEME_COLOR = "#f8f9fc"


class UnifiedSiteBuilder:
    """Build the one public site from the clean SQLite fact store."""

    def __init__(
        self,
        root: Path,
        database: Database,
        tag_rules: TagRules,
        *,
        workspace_directory: Path | None = None,
        site_directory: Path | None = None,
        reports_directory: Path | None = None,
        changelog_path: Path | None = None,
        excluded_subject_ids: frozenset[int] = frozenset(),
        reporter: ProgressReporter | None = None,
    ) -> None:
        self.root = root.resolve()
        self.database = database
        self.tag_rules = tag_rules
        self.workspace_directory = (
            workspace_directory or self.root / "workspace"
        ).resolve()
        self.site_directory = (site_directory or self.root / "dist" / "site").resolve()
        self.reports_directory = (
            reports_directory or self.workspace_directory / "reports"
        ).resolve()
        self.changelog_path = (changelog_path or self.root / "CHANGELOG.md").resolve()
        self.excluded_subject_ids = excluded_subject_ids
        self.reporter = reporter or NullProgressReporter()

    @property
    def state_path(self) -> Path:
        return self.workspace_directory / "build-state.json"

    def build(self, quarter: Quarter | None = None) -> SiteBuildRun:
        """Build all managed quarters, optionally validating a requested quarter."""
        started = monotonic()
        scope_label = "all" if quarter is None else quarter.label
        self.reporter.start(
            stage="scope",
            message="building unified static site",
            current=scope_label,
        )
        try:
            facts = self._read_facts()
            try:
                changelog = load_changelog(self.changelog_path)
            except ChangelogError as error:
                raise BuildError(str(error)) from error
            writer = IncrementalSiteWriter(
                self.site_directory,
                self.workspace_directory,
            )
            writer.recover()
            previous = read_build_state(self.state_path)
            managed_quarters = tuple(
                sorted(item.label for item in facts.state_by_quarter)
            )
            appearance_quarters = {
                item.label for item in facts.by_quarter
            }
            available = managed_quarters
            if quarter is not None and quarter.label not in available:
                if previous is None or quarter.label not in previous.quarters:
                    raise BuildError(
                        f"quarter is not managed: {quarter.label}"
                    )
            blocked = _blocked_quarters(facts)
            eligible = tuple(label for label in managed_quarters if label not in blocked)
            retained_blocked, omitted = self._retained_quarters(
                previous, blocked, required=True
            )
            public_scope_changed = (
                previous is not None
                and set(eligible).union(retained_blocked) != previous.quarters.keys()
            )
            projection_labels = eligible
            retained_scope: dict[str, tuple[str, ...]] = {}
            if quarter is not None and previous is not None and not public_scope_changed:
                target = quarter.label
                other_eligible = tuple(label for label in eligible if label != target)
                reusable, missing = self._retained_quarters(previous, other_eligible)
                if not missing:
                    projection_labels = (target,) if target in eligible else ()
                    retained_scope = reusable
            retained_dependencies = retained_blocked | retained_scope
            retained = tuple(sorted(retained_dependencies))
            unmanaged = tuple(sorted(appearance_quarters - set(managed_quarters)))
            tints = CoverTints(previous.cover_tints if previous else {})
            quarter_projections = self._project_quarters(facts, projection_labels, tints)
            years = self._project_years(quarter_projections)
            archive = project_archive_index(quarter_projections)
            sources = self._shared_assets()
            css = sources["assets/app.css"]
            js = sources["assets/app.js"]
            shared = shared_fingerprint(
                stylesheet=css,
                script=js,
                tag_rules=self.tag_rules,
                excluded_subject_ids=self.excluded_subject_ids,
                pwa_assets={
                    path: content
                    for path, content in sources.items()
                    if path not in {"assets/app.css", "assets/app.js"}
                },
                changelog={
                    "application_version": __version__,
                    "document": changelog.to_dict(),
                },
                cover_preview_rule=COVER_PREVIEW_RULE,
            )
            quarter_projections, years, archive, current = assign_fingerprints(
                quarter_projections,
                years,
                archive,
                shared=shared,
            )
            years, archive = self._merge_retained_indexes(years, archive, retained)
            current = _merge_retained_state(current, previous, retained, years, archive)
            dirty = derive_dirty_set(
                previous,
                current,
                available_quarters=tuple(item.quarter for item in quarter_projections),
            )
            dirty = replace(
                dirty,
                skipped_quarters=tuple(
                    sorted(set(dirty.skipped_quarters) | set(retained) | set(blocked))
                ),
            )
            plan = self._plan_site(
                facts,
                quarter_projections,
                years,
                archive,
                sources,
                changelog=changelog,
                retained_dependencies=retained_dependencies,
                previous=previous,
                dirty=dirty,
                public_scope_changed=public_scope_changed,
            )
            validate_plan(
                plan,
                quarter_projections,
                archive,
                self.excluded_subject_ids,
            )
            write_state = replace(
                current,
                cover_tints=tints.snapshot(
                    spec.content_hash
                    for path, spec in plan.specs.items()
                    if spec.content_hash and ORIGINAL_COVER_PATH.fullmatch(path)
                ),
                artifacts={} if previous is None else previous.artifacts,
                artifact_sizes={} if previous is None else previous.artifact_sizes,
            )
            result = writer.apply(
                plan,
                write_state,
                validate_staged=lambda mapping: self._validate_desired(mapping, plan),
                validate_final=lambda site: self._validate_final(
                    site, plan, full=previous is None
                ),
            )
            warnings = tuple(
                warning
                for item in quarter_projections
                for warning in item.warnings
            )
            warnings += tuple(
                f"quarter {label} is blocked; retained last-known-good artifacts"
                for label in retained
            )
            warnings += tuple(
                f"quarter {label} is blocked; no last-known-good artifacts available"
                for label in omitted
            )
            warnings += tuple(
                f"quarter {label} is not managed by sync_state; omitted from public site"
                for label in unmanaged
            )
            return self._write_report(
                scope_label,
                dirty,
                result,
                warnings,
                (),
                started,
                current,
                retained_quarters=retained,
                blocked_new_quarters=omitted,
            )
        except BuildBlockedError as error:
            raise BuildBlocked(str(error)) from error
        except (ProjectionError, SiteWriteError) as error:
            raise BuildError(str(error)) from error

    def _read_facts(self) -> ArchiveFacts:
        self.reporter.stage(stage="database", message="reading SQLite facts")
        try:
            return ArchiveFactsReader(
                self.database, self.workspace_directory
            ).read(self.excluded_subject_ids)
        except ProjectionError:
            raise

    def _project_quarters(
        self, facts: ArchiveFacts, eligible: tuple[str, ...], tints: CoverTints
    ) -> tuple[QuarterProjection, ...]:
        allowed = set(eligible)
        projections: list[QuarterProjection] = []
        for quarter in sorted(facts.state_by_quarter):
            label = quarter.label
            if label not in allowed:
                continue
            self.reporter.progress(
                stage="projection", current=label, completed=len(projections) + 1
            )
            projections.append(
                project_quarter(
                    facts,
                    quarter,
                    self.tag_rules,
                    self.workspace_directory,
                    cover_tint=tints.resolve,
                )
            )
        return tuple(projections)

    @staticmethod
    def _project_years(
        quarters: tuple[QuarterProjection, ...],
    ) -> tuple[YearCatalogProjection, ...]:
        grouped: defaultdict[int, list[QuarterProjection]] = defaultdict(list)
        for quarter in quarters:
            grouped[int(quarter.quarter[:4])].append(quarter)
        return tuple(
            project_year(year, tuple(values))
            for year, values in sorted(grouped.items())
        )

    def _retained_quarters(
        self, previous: BuildState | None, labels: tuple[str, ...], *, required: bool = False
    ) -> tuple[dict[str, tuple[str, ...]], tuple[str, ...]]:
        """Verify each retained package against both disk and the prior build state."""
        retained: dict[str, tuple[str, ...]] = {}
        omitted: list[str] = []
        verified: dict[str, ArtifactIdentity] = {}

        def read(relative: str) -> bytes:
            try:
                content = (self.site_directory / relative).read_bytes()
            except OSError as error:
                raise BuildError(f"previous artifact is unavailable: {relative}") from error
            actual = hashlib.sha256(content).hexdigest(), len(content)
            if previous is None or actual != (
                previous.artifacts.get(relative), previous.artifact_sizes.get(relative)
            ):
                raise BuildError(f"previous artifact does not match build state: {relative}")
            verified[relative] = actual
            return content

        def identity(relative: str) -> ArtifactIdentity:
            if relative not in verified:
                read(relative)
            return verified[relative]

        for label in sorted(labels):
            recorded = previous is not None and label in previous.quarters
            _, _, manifest_path = quarter_paths(label)
            old_manifest = self.site_directory / f"data/offline/{label}.json"
            if not recorded and not any(
                (self.site_directory / relative).exists() for relative in quarter_paths(label)
            ) and not old_manifest.is_file():
                omitted.append(label)
                continue
            try:
                if not recorded:
                    raise BuildError("previous build state is missing for this quarter")
                if (
                    not (self.site_directory / manifest_path).is_file()
                    and old_manifest.is_file()
                ):
                    raise BuildError("older offline package requires a rebuild from complete facts")
                paths = validate_quarter_package(label, read, identity)
                self._check_retained_indexes(label, read)
            except BuildError as error:
                if required:
                    raise BuildError(
                        f"cannot retain quarter {label}: {error}; previous site kept"
                    ) from error
                omitted.append(label)
            else:
                retained[label] = paths
        return retained, tuple(omitted)

    @staticmethod
    def _check_retained_indexes(label: str, read: Callable[[str], bytes]) -> None:
        def read_json(relative: str) -> dict[str, object]:
            try:
                value = json.loads(read(relative))
            except (UnicodeError, ValueError) as error:
                raise BuildError(f"previous metadata is invalid: {relative}") from error
            if not isinstance(value, dict):
                raise BuildError(f"previous metadata is invalid: {relative}")
            return value

        _, data_path, _ = quarter_paths(label)
        archive_entries = read_json(ARCHIVE_INDEX).get("quarters")
        if not isinstance(archive_entries, list) or not any(
            isinstance(item, dict) and item.get("quarter") == label for item in archive_entries
        ):
            raise BuildError("previous archive index is missing this quarter")
        year_records = read_json(year_catalog_path(int(label[:4]))).get("records")
        if not isinstance(year_records, list):
            raise BuildError("previous year catalog is invalid")
        retained_count = sum(
            isinstance(item, dict) and item.get("quarter") == label for item in year_records
        )
        if retained_count != len(quarter_items(read_json(data_path))):
            raise BuildError("previous year catalog does not match quarter data")

    def _merge_retained_indexes(
        self,
        years: tuple[YearCatalogProjection, ...],
        archive: ArchiveIndexProjection,
        retained: tuple[str, ...],
    ) -> tuple[tuple[YearCatalogProjection, ...], ArchiveIndexProjection]:
        """Merge retained last-good index records without reading uncertain facts."""
        if not retained:
            return years, archive
        old_archive = _read_site_json(self.site_directory / ARCHIVE_INDEX)
        old_entries = {
            str(item.get("quarter")): item
            for item in old_archive.get("quarters", [])
            if isinstance(item, dict) and isinstance(item.get("quarter"), str)
        }
        merged_entries = {
            str(item.get("quarter")): item
            for item in archive.quarters
            if isinstance(item, dict) and isinstance(item.get("quarter"), str)
        }
        for label in retained:
            entry = old_entries.get(label)
            if entry is not None:
                merged_entries[label] = entry
        ordered_entries = tuple(merged_entries[label] for label in sorted(merged_entries))
        old_year_records: dict[int, tuple[dict[str, object], ...]] = {}
        old_year_revisions: dict[int, str] = {}
        for year in sorted({int(label[:4]) for label in retained}):
            payload = _read_site_json(
                self.site_directory / "data" / "catalog" / f"{year:04d}.json"
            )
            records = tuple(
                item
                for item in payload.get("records", [])
                if isinstance(item, dict) and str(item.get("quarter")) in retained
            )
            old_year_records[year] = records
            revision = payload.get("revision")
            if isinstance(revision, str):
                old_year_revisions[year] = revision
        current_by_year = {item.year: item for item in years}
        merged_years: list[YearCatalogProjection] = []
        for year in sorted(set(current_by_year) | set(old_year_records)):
            current = current_by_year.get(year)
            retained_records = old_year_records.get(year, ())
            if current is None:
                merged_years.append(
                    YearCatalogProjection(
                        year,
                        retained_records,
                        old_year_revisions.get(year, ""),
                    )
                )
                continue
            if not retained_records:
                merged_years.append(current)
                continue
            records = tuple(sorted(
                (*retained_records, *current.records),
                key=lambda item: (str(item.get("quarter", "")), int(item.get("id", 0)), str(item.get("appearance", ""))),
            ))
            merged_years.append(
                YearCatalogProjection(
                    year,
                    records,
                    fingerprint(
                        {
                            "projection": PROJECTION_VERSION,
                            "year": year,
                            "records": records,
                            "quarters": sorted({str(item.get("quarter")) for item in records}),
                        }
                    ),
                )
            )
        merged_year_labels = tuple(item.year for item in merged_years)
        latest = sorted(merged_entries)[-1] if merged_entries else None
        old_shape = {
            "years": old_archive.get("years"),
            "quarters": old_archive.get("quarters"),
            "latest_quarter": old_archive.get("latest_quarter"),
        }
        new_shape = {
            "years": list(merged_year_labels),
            "quarters": list(ordered_entries),
            "latest_quarter": latest,
        }
        revision = old_archive.get("revision") if old_shape == new_shape else None
        archive_revision = (
            revision
            if isinstance(revision, str)
            else fingerprint(
                {
                    "projection": PROJECTION_VERSION,
                    **new_shape,
                }
            )
        )
        return tuple(merged_years), ArchiveIndexProjection(
            merged_year_labels,
            ordered_entries,
            latest,
            archive_revision,
        )

    def _shared_assets(self) -> dict[str, bytes]:
        assets: dict[str, bytes] = {}
        for output, source in PWA_SOURCE_PATHS.items():
            path = self.root / Path(source)
            try:
                assets[output] = path.read_bytes()
            except OSError as error:
                try:
                    relative = path.relative_to(self.root).as_posix()
                except ValueError:
                    relative = path.name
                raise BuildError(
                    f"required frontend source asset is unavailable: {relative}"
                ) from error
        return assets

    def _plan_site(
        self,
        facts: ArchiveFacts,
        quarters: tuple[QuarterProjection, ...],
        years: tuple[YearCatalogProjection, ...],
        archive: ArchiveIndexProjection,
        sources: Mapping[str, bytes],
        *,
        changelog: ChangelogDocument,
        retained_dependencies: Mapping[str, tuple[str, ...]],
        previous: BuildState | None,
        dirty: DirtySet,
        public_scope_changed: bool,
    ) -> ArtifactPlan:
        """Plan only affected artifacts; content is materialized for dirty paths."""
        specs: dict[str, ArtifactSpec] = {}
        previous_artifacts = {} if previous is None else dict(previous.artifacts)
        previous_sizes = {} if previous is None else dict(previous.artifact_sizes)

        def needs(path: str, scope_dirty: bool) -> bool:
            return (
                previous is None
                or scope_dirty
                or path not in previous_artifacts
                or not (self.site_directory / Path(path)).is_file()
            )

        def generated(
            path: str,
            kind: str,
            producer: Callable[[], bytes],
            scope_dirty: bool,
        ) -> None:
            if not needs(path, scope_dirty):
                specs[path] = ArtifactSpec(
                    path,
                    previous_artifacts[path],
                    previous_sizes.get(path),
                    kind,
                )
                return
            value = producer()
            specs[path] = ArtifactSpec(
                path,
                hashlib.sha256(value).hexdigest(),
                len(value),
                kind,
                value,
            )

        for path in SHELL_STATIC_PATHS:
            generated(
                path,
                "shared",
                lambda path=path: sources[path],
                dirty.shared_dirty,
            )
        asset_paths = []
        for logical in APP_ASSETS:
            content = sources[logical]
            digest = hashlib.sha256(content).hexdigest()
            path = app_asset_path(logical, digest)
            specs[path] = ArtifactSpec(path, digest, len(content), "shared", content)
            asset_paths.append(path)
        app_assets = tuple(asset_paths)
        generated(
            ROOT_PAGE,
            "root",
            lambda: _root_html(app_assets),
            dirty.shared_dirty,
        )
        generated(
            ARCHIVE_PAGE,
            "archive-shell",
            lambda: _archive_html(app_assets),
            dirty.shared_dirty,
        )
        generated(
            SETTINGS_PAGE,
            "shared-shell",
            lambda: _settings_html(app_assets, changelog, __version__),
            dirty.shared_dirty,
        )

        @cache
        def shell_manifest() -> dict[str, object]:
            return pwa_shell_manifest(specs, app_assets)

        generated(
            SHELL_MANIFEST,
            "pwa-shell",
            lambda: json_bytes(shell_manifest()),
            dirty.shared_dirty,
        )
        generated(
            SERVICE_WORKER,
            "service-worker",
            lambda: service_worker_bytes(
                sources[SERVICE_WORKER], str(shell_manifest()["revision"])
            ),
            dirty.shared_dirty,
        )
        generated(
            ARCHIVE_INDEX,
            "archive-index",
            lambda: json_bytes(archive.to_dict()),
            dirty.archive_dirty,
        )
        for year in years:
            generated(
                year_catalog_path(year.year),
                "year-catalog",
                lambda year=year: json_bytes(year.to_dict()),
                str(year.year) in dirty.dirty_years,
            )

        subject_by_id = {subject.subject_id: subject for subject in facts.subjects}
        quarter_dirty = set(dirty.dirty_quarters)
        available_quarters = tuple(
            label
            for item in archive.quarters
            if isinstance((label := item.get("quarter")), str)
        )
        for quarter in quarters:
            label = quarter.quarter
            page_path, data_path, manifest_path = quarter_paths(label)
            data_dirty = label in quarter_dirty or dirty.shared_dirty
            # A retained page can still pin the shared assets or cover rule
            # from the build before its quarter was blocked.
            was_retained = (
                previous is not None and previous.quarter_status.get(label) == "retained"
            )
            page_dirty = data_dirty or public_scope_changed or was_retained
            generated(
                data_path,
                "quarter-json",
                lambda quarter=quarter: json_bytes(quarter.to_dict()),
                data_dirty,
            )
            generated(
                page_path,
                "quarter-html",
                lambda quarter=quarter: _quarter_html(
                    quarter,
                    app_assets,
                    available_quarters,
                    data_revision=specs[data_path].content_hash or "",
                ),
                page_dirty,
            )
            for item in (
                *quarter.tv_premiere,
                *quarter.tv_continuing,
                *quarter.movie_premiere,
            ):
                if not item.cover_hash:
                    continue
                subject = subject_by_id.get(item.subject_id)
                if subject is None or subject.cover is None:
                    continue
                relative = original_cover_path(item.subject_id)
                if relative in specs:
                    continue
                cover = subject.cover
                reusable = (
                    relative in previous_artifacts
                    and previous_artifacts[relative] == cover.content_hash
                    and (self.site_directory / Path(relative)).is_file()
                    and (
                        previous_sizes.get(relative) is None
                        or previous_sizes[relative] == cover.size_bytes
                    )
                )
                specs[relative] = ArtifactSpec(
                    relative,
                    cover.content_hash,
                    cover.size_bytes,
                    "cover",
                    None if reusable else cover.source_path,
                )
                preview = cover_preview_path(item.cover_url)
                if preview is not None and preview not in specs:
                    target = self.site_directory / preview
                    preview_size = previous_sizes.get(preview)
                    if (
                        preview in previous_artifacts
                        and preview_size is not None
                        and target.is_file()
                        and target.stat().st_size == preview_size
                    ):
                        specs[preview] = _reused_spec(
                            preview, previous_artifacts, previous_sizes
                        )
                    else:
                        value = cover_preview_bytes(
                            cover.source_path, cover.content_hash, cover.size_bytes
                        )
                        specs[preview] = ArtifactSpec(
                            preview, hashlib.sha256(value).hexdigest(),
                            len(value), "cover-preview", value,
                        )
            generated(
                manifest_path,
                "offline-manifest",
                lambda quarter=quarter: offline_manifest_bytes(quarter, specs, app_assets),
                page_dirty,
            )
        for label, paths in retained_dependencies.items():
            for relative in paths:
                prior = _reused_spec(relative, previous_artifacts, previous_sizes)
                current = specs.get(relative)
                if current is None:
                    specs[relative] = prior
                elif (current.content_hash, current.size_bytes) != (
                    prior.content_hash, prior.size_bytes
                ):
                    raise BuildError(
                        f"retained quarter {label} resource conflicts with current output: "
                        f"{relative}; previous site kept"
                    )
        return ArtifactPlan(specs)

    def _validate_desired(
        self, desired: Mapping[str, bytes], plan: ArtifactPlan
    ) -> None:
        if len(desired) == len(plan.specs):
            validate_full_site(desired, self.excluded_subject_ids)
            return
        validate_dirty_artifacts(
            desired,
            plan,
            self.site_directory,
            self.excluded_subject_ids,
        )

    def _validate_final(
        self, site: Path, plan: ArtifactPlan, *, full: bool = False
    ) -> None:
        if full:
            mapping = {
                path.relative_to(site).as_posix(): path.read_bytes()
                for path in site.rglob("*")
                if path.is_file()
            }
            validate_full_site(mapping, self.excluded_subject_ids)
            return
        validate_scoped_site(site, plan, self.excluded_subject_ids)

    def _write_report(
        self,
        scope: str,
        dirty: DirtySet,
        result: PatchResult,
        warnings: tuple[str, ...],
        errors: tuple[str, ...],
        started: float,
        state: BuildState | None = None,
        *,
        retained_quarters: tuple[str, ...] = (),
        blocked_new_quarters: tuple[str, ...] = (),
    ) -> SiteBuildRun:
        self.reports_directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        report_path = self.reports_directory / f"build-{scope}-{stamp}.json"
        report = {
            "scope": scope,
            "dirty_quarters": list(dirty.dirty_quarters),
            "skipped_quarters": list(dirty.skipped_quarters),
            "dirty_years": list(dirty.dirty_years),
            "archive_dirty": dirty.archive_dirty,
            "shared_dirty": dirty.shared_dirty,
            "written_artifacts_count": len(result.written),
            "written_files_sample": list(result.written[:20]),
            "deleted_artifacts_count": len(result.deleted),
            "deleted_files_sample": list(result.deleted[:20]),
            "reused_files_sample": list(result.reused[:20]),
            "planned_dirty_files": len(result.staged),
            "generated_small_files": result.generated_small_files,
            "cover_files_read": result.cover_files_read,
            "cover_files_copied": result.cover_files_copied,
            "stale_files_deleted": len(result.deleted),
            "reused_artifacts_count": len(result.reused),
            "retained_quarters": list(retained_quarters),
            "blocked_new_quarters": list(blocked_new_quarters),
            "warnings": list(warnings),
            "errors": list(errors),
            "fingerprints": {
                "shared": state.shared if state else None,
                "quarters": dict(state.quarters) if state else {},
                "years": dict(state.years) if state else {},
                "archive": state.archive if state else None,
            },
            "duration_seconds": round(monotonic() - started, 3),
        }
        report_path.write_bytes(json_bytes(report))
        self.reporter.complete(
            stage="summary",
            message="unified static site build complete",
            counters={
                "written": len(result.written),
                "deleted": len(result.deleted),
                "skipped": len(dirty.skipped_quarters),
            },
        )
        return SiteBuildRun(scope, report_path, dirty, result, warnings, errors)


class SiteBuildRun:
    """Summary returned by one offline build invocation."""

    def __init__(
        self,
        scope: str,
        report_path: Path,
        dirty: DirtySet,
        patch: PatchResult,
        warnings: tuple[str, ...],
        errors: tuple[str, ...],
    ) -> None:
        self.scope = scope
        self.report_path = report_path
        self.dirty = dirty
        self.patch = patch
        self.warnings = warnings
        self.errors = errors


def _root_html(app_assets: tuple[str, ...]) -> bytes:
    body = (
        '<main id="main-content" tabindex="-1" class="root-entry">'
        f'<div class="entry-brand"><div class="brand">{MARK}Bangumi Side B</div>{_update_notice()}</div>'
        f'<div class="entry-landscape">{COAST}</div>'
        '<div class="entry-status" role="status" aria-atomic="true">'
        '<h1 data-root-title tabindex="-1">正在打开最新季度…</h1>'
        '<p data-root-hint>也可以先浏览档案或管理离线资料。</p></div>'
        '<nav data-entry-links aria-label="浏览入口">'
        '<button type="button" class="button button--ink" data-root-retry hidden>重新加载</button>'
        '<a href="archive/index.html">播出档案 <span aria-hidden="true">→</span></a>'
        '<a href="settings/index.html">离线与设置 <span aria-hidden="true">→</span></a>'
        '</nav></main>'
    )
    return _page(
        "Bangumi Side B｜MyKr",
        body,
        "",
        app_assets,
        data_attrs={
            "data-page": "root",
            "data-archive-index-url": "data/archive-index.json",
        },
    )


def _media_switch() -> str:
    return (
        '<div class="mode-switch" role="tablist" aria-label="媒体类型">'
        '<button type="button" role="tab" data-media-mode="tv" aria-selected="true">TV</button>'
        '<button type="button" role="tab" data-media-mode="movie" aria-selected="false">剧场版</button></div>'
    )


def _empty_results() -> str:
    return (
        '<section class="no-results" data-no-results hidden>'
        '<svg aria-hidden="true" viewBox="0 0 88 60" fill="none">'
        '<rect x="10" y="12" width="40" height="40" rx="8" '
        'transform="rotate(-12 10 12)" fill="currentColor" opacity=".13"/>'
        '<rect x="24" y="8" width="40" height="43" rx="8" class="empty-page"/>'
        '<g stroke="currentColor" stroke-width="2.5" stroke-linecap="round">'
        '<path d="M34 19h18m-18 8h9m-9 8h5" opacity=".48"/>'
        '<circle cx="59" cy="36" r="12" class="empty-page"/>'
        '<path d="m68 45 10 10" stroke-width="4"/></g></svg>'
        '<div role="status" aria-atomic="true"><strong></strong><p></p></div>'
        '<div class="no-results__actions">'
        '<button type="button" class="button button--ink" data-edit-query>修改搜索</button>'
        '<button type="button" class="button" data-clear-all>清除筛选</button>'
        '</div></section>'
    )


_BROWSE_FOOTER = (
    '<footer class="site-footer browse-footer"><p>Bangumi Side B · MyKr</p>'
    '<div class="browse-return" data-browse-return hidden>'
    '<button type="button">'
    '<svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true">'
    '<path d="M4 3h12M4.5 11.5 10 6l5.5 5.5M10 6v11" fill="none" '
    'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
    'stroke-linejoin="round"/></svg>回到顶部</button></div></footer>'
)


def _browse_controls(*, quarter: bool) -> str:
    return (
        '<div class="browser-controls">'
        + (_media_switch() if quarter else "")
        + '<label class="search-field"><span class="sr-only">搜索作品</span>'
        '<input type="search" data-search placeholder="搜索片名、别名或 ID" autocomplete="off"></label>'
        '<button type="button" class="control-button" data-filter-toggle aria-expanded="false" aria-controls="filter-panel">筛选 <span data-filter-count></span></button>'
        '<button type="button" class="control-button" data-sort-toggle aria-haspopup="menu" aria-expanded="false" aria-controls="sort-popover">评分：高到低</button>'
        '<div class="page-size"><div data-page-size aria-label="每页数量"></div></div>'
        '<div class="view-switch" role="group" aria-label="结果视图">'
        '<button type="button" data-view-mode="grid" aria-pressed="true" aria-label="网格视图" title="网格视图"><svg viewBox="0 0 20 20" aria-hidden="true"><path fill="currentColor" d="M2 2h7v7H2zM11 2h7v7h-7zM2 11h7v7H2zM11 11h7v7h-7z"/></svg></button>'
        '<button type="button" data-view-mode="list" aria-pressed="false" aria-label="列表视图" title="列表视图"><svg viewBox="0 0 20 20" aria-hidden="true"><path stroke="currentColor" stroke-width="2" stroke-linecap="round" d="M3 4h1m4 0h9M3 10h1m4 0h9M3 16h1m4 0h9"/></svg></button></div></div>'
        '<div class="sort-popover" id="sort-popover" data-sort-popover role="menu" aria-label="排序" hidden></div>'
        '<div class="active-filter-strip" data-active-filters hidden></div>'
    )


def _archive_html(app_assets: tuple[str, ...]) -> bytes:
    body = (
        _site_header("../index.html", "../archive/index.html", "../settings/index.html", "ARCHIVE")
        + '<main id="main-content" tabindex="-1" class="archive-page" data-archive-app data-page="archive" data-workspace-mode="scope" data-view-mode="grid" '
        f'data-archive-index-url="../data/archive-index.json" data-site-root="../" data-cover-preview-rule="{cover_preview_rule_id()}" aria-busy="true">'
        '<section class="archive-intro">'
        f'{COAST}<div><h1>播出档案</h1>'
        '<p class="archive-intro__summary">按时间浏览电视动画与剧场版</p></div></section>'
        '<section class="archive-selector" aria-label="Archive scope">'
        '<div class="scope-tabs" role="tablist" aria-label="时间范围">'
        '<button type="button" role="tab" id="scope-tab-quarter" aria-controls="scope-panel-quarter" data-scope-choice="quarter" aria-selected="false" tabindex="-1">季度</button>'
        '<button type="button" role="tab" id="scope-tab-year" aria-controls="scope-panel-year" data-scope-choice="year" aria-selected="true">年度</button>'
        '<button type="button" role="tab" id="scope-tab-range" aria-controls="scope-panel-range" data-scope-choice="range" aria-selected="false" tabindex="-1">跨年</button>'
        '<button type="button" role="tab" id="scope-tab-local" aria-controls="scope-panel-local" data-scope-choice="local" aria-selected="false" tabindex="-1">仅本机</button>'
        '</div>'
        '<div class="archive-selector__panel" id="scope-panel-quarter" aria-labelledby="scope-tab-quarter" data-archive-quarter-selector role="tabpanel" hidden>'
        '<p class="loading-state">正在读取季度索引…</p></div>'
        '<div class="archive-selector__panel" id="scope-panel-year" aria-labelledby="scope-tab-year" data-archive-year-selector role="tabpanel">'
        '<span class="field-label" id="archive-year-label">年份</span>'
        '<div id="archive-year" data-archive-year-select aria-labelledby="archive-year-label"></div></div>'
        '<div class="archive-selector__panel archive-range" id="scope-panel-range" aria-labelledby="scope-tab-range" data-archive-range-selector role="tabpanel" hidden>'
        '<label class="field-label" for="archive-from">起始年份</label>'
        '<input id="archive-from" data-archive-from inputmode="numeric" type="number" disabled>'
        '<label class="field-label" for="archive-to">结束年份</label>'
        '<input id="archive-to" data-archive-to inputmode="numeric" type="number" disabled>'
        '<div class="archive-range__shortcuts"><button type="button" data-range-shortcut="5" disabled>近 5 年</button>'
        '<button type="button" data-range-shortcut="10" disabled>近 10 年</button><button type="button" data-range-shortcut="all" disabled>全部</button></div>'
        '<button type="button" class="button button--ink" data-range-apply disabled>显示范围</button></div>'
        '<div class="archive-selector__panel archive-local" id="scope-panel-local" aria-labelledby="scope-tab-local" data-archive-local-selector role="tabpanel" hidden>'
        '<p>仅查询此设备中已下载并通过完整性校验的季度资料，不读取年度目录或网络补全。</p>'
        '<p data-local-status role="status" aria-live="polite">选择后读取本机可用季度。</p>'
        '<a href="../settings/index.html">管理离线季度 · Settings</a></div>'
        '</section>'
        '<div class="archive-recovery" data-archive-recovery hidden>'
        '<div role="status" aria-atomic="true"><strong data-recovery-title></strong>'
        '<p>可以重试、换个范围，或在“仅本机”查看已下载的资料。</p></div>'
        '<button type="button" class="button button--ink" data-archive-retry>重新加载</button>'
        '</div>'
        '<section class="archive-browser" data-archive-browser aria-busy="true">'
        '<div class="archive-browser__toolbar">'
        + _media_switch()
        + '<div class="archive-browser__scope" data-archive-scope-label></div></div>'
        '<div class="archive-layout" data-archive-layout>'
        '<section class="master-pane" aria-label="Archive results" aria-busy="true" inert>'
        + _browse_controls(quarter=False)
        + '<p class="results-summary" data-results-summary>正在读取档案索引…</p>'
        '<div class="archive-pending-space" data-archive-pending aria-hidden="true" inert></div>'
        '<div class="results-sections" data-list-sections></div>'
        + _empty_results()
        + '<nav class="pager" data-pager aria-label="结果分页"></nav></section>'
        '<aside class="workspace" data-workspace aria-live="polite">'
        '<section class="workspace-panel workspace-panel--scope" data-scope-panel aria-busy="true">'
        '<p class="loading-state">正在读取档案索引…</p></section>'
        '<section class="workspace-panel" id="detail-panel" data-detail-panel hidden></section>'
        '<section class="workspace-panel" id="filter-panel" data-filter-panel hidden></section>'
        '</aside></div></section></main>'
        + _BROWSE_FOOTER
    )
    return _page(
        "Archive · Bangumi Side B｜MyKr",
        body,
        "../",
        app_assets,
        body_class="season-archive",
        data_attrs={"data-page": "archive"},
    )


def _theme_choice(value: str, label: str, icon: str) -> str:
    return (
        f'<button type="button" data-theme-choice="{value}" aria-pressed="false">'
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
        f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="{icon}"/>'
        '<path class="theme-check" stroke-width="2.8" d="M4.5 12.5l5 5 10-11"/></svg>'
        f'{label}</button>'
    )


def _settings_html(
    app_assets: tuple[str, ...], changelog: ChangelogDocument, app_version: str
) -> bytes:
    body = (
        _site_header("../index.html", "../archive/index.html", "../settings/index.html", "SETTINGS")
        + '<main id="main-content" tabindex="-1" class="reference-page settings-page" data-pwa-settings '
        'data-archive-index-url="../data/archive-index.json"><section class="archive-intro">'
        f'{COAST}<div><h1>设置</h1>'
        '<p class="archive-intro__summary">管理离线季度、下载任务、存储与应用。</p>'
        '</div></section>'
        '<section class="appearance" aria-labelledby="appearance-title"><h2 id="appearance-title">外观</h2>'
        '<div class="theme-picker" role="group" aria-labelledby="appearance-title">'
        + _theme_choice("system", "跟随系统", "M12 2a10 10 0 1 0 0 20 10 10 0 1 0 0-20v20")
        + _theme_choice("light", "浅色", "M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.4 1.4m11.2 11.2L19 19M5 19l1.4-1.4M17.6 6.4 19 5")
        + _theme_choice("dark", "深色", "M21 14A9 9 0 0 1 10 3a9.2 9.2 0 1 0 11 11Z")
        + '</div></section><div class="settings-sections">'
        '<section class="settings-section" aria-labelledby="settings-queue-title">'
        '<header><h2 id="settings-queue-title" tabindex="-1">下载任务</h2></header>'
        '<div data-settings-queue><p class="loading-state">正在读取任务…</p></div></section>'
        '<div class="settings-columns">'
        '<section class="settings-section" aria-labelledby="settings-offline-title">'
        '<header class="offline-library"><h2 id="settings-offline-title" tabindex="-1">离线季度</h2>'
        '<button type="button" data-more-quarters hidden aria-expanded="false" '
        'aria-controls="settings-quarters"></button></header>'
        '<div class="settings-offline-content">'
        f'{_offline_season_symbols()}'
        '<div class="settings-feedback" data-settings-index hidden>'
        '<span role="status" tabindex="-1"></span>'
        '<button type="button" class="button" data-index-retry hidden>重新加载</button></div>'
        '<div id="settings-quarters" data-settings-quarters>'
        '<p class="loading-state">正在读取季度状态…</p></div></div></section>'
        '<div class="settings-tools">'
        '<section class="settings-section" aria-labelledby="settings-selector-title">'
        '<header><h2 id="settings-selector-title" tabindex="-1">批量下载</h2></header>'
        '<div data-settings-selector><p class="loading-state">正在读取可用季度…</p></div></section>'
        '<section class="settings-section" aria-labelledby="settings-storage-title">'
        '<header><h2 id="settings-storage-title">存储与应用</h2></header>'
        '<div data-settings-storage><p class="loading-state">正在读取浏览器存储…</p></div></section>'
        '</div></div>'
        '<section class="settings-section" aria-labelledby="settings-diagnostics-title">'
        '<header><h2 id="settings-diagnostics-title">高级诊断</h2></header>'
        '<div><section class="settings-about" aria-labelledby="settings-app-title">'
        '<h3 id="settings-app-title">关于 Bangumi Side B</h3>'
        '<dl class="settings-facts"><div><dt>产品</dt><dd>Bangumi Side B｜MyKr</dd></div>'
        '<div><dt>作者</dt><dd>MyKr</dd></div>'
        f'<div><dt>版本</dt><dd>{html.escape(app_version)}</dd></div></dl></section>'
        '<div data-settings-app><p class="loading-state">正在读取离线能力状态…</p></div></div></section>'
        '<section class="settings-section" aria-labelledby="settings-changelog-title">'
        '<header><h2 id="settings-changelog-title">更新日志</h2></header>'
        f'<div class="settings-changelog"><dl class="settings-facts">'
        f'<div><dt>当前程序版本</dt><dd>{html.escape(app_version)}</dd></div></dl>'
        f'{_changelog_releases_html(changelog)}</div></section>'
        '</div></main>'
        '<footer class="site-footer"><p>Bangumi Side B · MyKr</p><p>离线下载仅使用当前站点的同源、逐文件校验资源。</p></footer>'
    )
    return _page(
        "Settings · Bangumi Side B｜MyKr",
        body,
        "../",
        app_assets,
        body_class="season-archive",
        data_attrs={"data-page": "settings"},
    )


def _changelog_releases_html(changelog: ChangelogDocument) -> str:
    """Render grouped concrete releases without Markdown/HTML passthrough."""
    groups = group_releases_for_settings(changelog)
    rendered = [
        _changelog_release_html(release)
        for release in groups.standalone
    ]
    for milestone in groups.milestones:
        children = "".join(
            _changelog_release_html(release)
            for release in milestone.releases
        )
        rendered.append(
            f'<details class="settings-changelog__milestone" '
            f'data-changelog-milestone="{html.escape(milestone.label, quote=True)}">'
            f'<summary><span>{html.escape(milestone.label)}</span>'
            f'<time datetime="{html.escape(milestone.date, quote=True)}">'
            f'{html.escape(milestone.date)}</time></summary>'
            f'<div class="settings-changelog__milestone-releases">{children}</div>'
            "</details>"
        )
    return '<div class="settings-changelog__releases">' + "".join(rendered) + "</div>"


def _changelog_release_html(release: ChangelogRelease) -> str:
    return (
        f'<section class="settings-changelog__release" '
        f'data-changelog-release="{html.escape(release.version, quote=True)}">'
        f'<h3 class="settings-changelog__release-title">{html.escape(release.heading)}</h3>'
        f'<div class="settings-changelog__body">{_changelog_blocks_html(release.blocks)}</div>'
        "</section>"
    )


def _changelog_blocks_html(
    blocks: tuple[ChangelogItem | ChangelogSection, ...],
) -> str:
    rendered: list[str] = []
    for block in blocks:
        if isinstance(block, ChangelogSection):
            rendered.append(
                f'<section class="settings-changelog__group"><h3>{html.escape(block.title)}</h3>'
                f'{_changelog_items_html(block.items)}</section>'
            )
        else:
            rendered.append(_changelog_items_html((block,)))
    return "".join(rendered)


def _changelog_items_html(items: tuple[ChangelogItem, ...]) -> str:
    rendered: list[str] = []
    in_list = False
    for item in items:
        if item.kind == "bullet":
            if not in_list:
                rendered.append("<ul>")
                in_list = True
            rendered.append(f"<li>{html.escape(item.text)}</li>")
            continue
        if in_list:
            rendered.append("</ul>")
            in_list = False
        rendered.append(f"<p>{html.escape(item.text)}</p>")
    if in_list:
        rendered.append("</ul>")
    return "".join(rendered)


_SEASON_MARKS = {
    "01": (
        "M12 2v20M9 4l3 3 3-3M9 20l3-3 3 3M3.3 7l17.4 10M4 10l4-1-1-4"
        "M20 14l-4 1 1 4M3.3 17 20.7 7M4 14l4 1-1 4M20 10l-4-1 1-4"
    ),
    "04": (
        "M9 8C4 1 20 1 15 8C21 1 26 16 17 13C25 17 12 26 12 17"
        "C12 26 -1 17 7 13C-2 16 3 1 9 8ZM12 12h.1"
    ),
    "07": (
        "M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0Z"
        "M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"
    ),
    "10": "M20 3C16 7 2 3 5 18c16 4 16-10 15-15ZM3 21l12-12M10 14h5",
}


def _offline_season_symbols() -> str:
    marks = "".join(
        f'<symbol id="season-{month}" viewBox="0 0 24 24"><path d="{path}"/></symbol>'
        for month, path in _SEASON_MARKS.items()
    )
    return (
        '<svg class="season-symbols" aria-hidden="true" width="0" height="0">'
        f'{marks}</svg>'
    )


def _quarter_slot(label: str, *, current: str, available: bool) -> str:
    year, month = label.split("-")
    start = int(month)
    name = f"{_SEASONS[month]}季"
    period = f"{start}–{start + 2}月"
    description = f"{html.escape(year)} {name}，{start} 月至 {start + 2} 月"
    key = html.escape(label, quote=True)
    mark = "M5 12l4.5 4.5L19 7" if current == label else _SEASON_MARKS[month]
    caption = (
        f'<span class="quarter-sheet__name"><svg viewBox="0 0 24 24" '
        f'width="18" height="18" aria-hidden="true"><path d="{mark}"/></svg>'
        f'{name}</span><span class="quarter-sheet__period">'
        f'{"暂无" if not available else period}</span>'
    )
    if not available:
        return (
            f'<span class="quarter-sheet__slot is-disabled" '
            f'data-quarter-option="{key}" aria-disabled="true">{caption}</span>'
        )
    selected = ' aria-current="page"' if current == label else ""
    return (
        f'<a class="quarter-sheet__slot is-available season-{month}" '
        f'data-quarter-option="{key}" aria-label="{description}" '
        f'href="../{key}/index.html"{selected}>{caption}</a>'
    )


def _quarter_navigation(current: str, available: tuple[str, ...]) -> str:
    title = f"{html.escape(current[:4])} {_SEASONS[current[-2:]]}季"
    available_labels = set(available) | {current}
    labels = sorted(available_labels)
    index = labels.index(current)
    previous = labels[index - 1] if index else None
    following = labels[index + 1] if index + 1 < len(labels) else None

    def item(label: str | None, relation: str) -> str:
        if label is None:
            return (
                f'<span class="quarter-nav__item is-disabled" '
                f'data-quarter-{relation} aria-disabled="true" aria-hidden="true">{"‹" if relation == "prev" else "›"}</span>'
            )
        return (
            f'<a class="quarter-nav__item" aria-label="{"上一季" if relation == "prev" else "下一季"} {html.escape(label)}" data-quarter-{relation} '
            f'href="../{html.escape(label, quote=True)}/index.html">'
            f'<span aria-hidden="true">{"‹" if relation == "prev" else "›"}</span>'
            "</a>"
        )

    by_year = {label[:4] for label in labels}
    year_groups: list[str] = []
    for year in sorted(by_year, reverse=True):
        slots = []
        for month in _SEASONS:
            label = f"{year}-{month}"
            slots.append(
                _quarter_slot(label, current=current, available=label in available_labels)
            )
        year_groups.append(
            f'<div class="quarter-sheet__year"><strong>{html.escape(year)}</strong>'
            f'<div class="quarter-sheet__slots">{"".join(slots)}</div></div>'
        )

    return (
        '<nav class="quarter-nav" data-quarter-nav aria-label="季度快速切换">'
        '<div class="quarter-nav__items">'
        f'<h1 aria-label="{title}"><button type="button" class="quarter-nav__item is-current" '
        f'aria-label="{title}，选择季度 {html.escape(current)}" '
        'data-quarter-selector aria-expanded="false" aria-haspopup="dialog" '
        'aria-controls="quarter-sheet">'
        f'<strong class="quarter-nav__season">{title}</strong>'
        f'<strong class="quarter-nav__code">{html.escape(current)}</strong>'
        '<span aria-hidden="true">⌄</span></button></h1>'
        f'{item(previous, "prev")}{item(following, "next")}</div>'
        '<div class="quarter-sheet" id="quarter-sheet" data-quarter-sheet hidden '
        'role="dialog" aria-label="选择季度"><div class="quarter-sheet__head">'
        '<strong>选择季度</strong>'
        '<button type="button" class="quarter-sheet__close" data-quarter-sheet-close '
        'aria-label="关闭季度选择"><svg aria-hidden="true" width="20" height="20" '
        'viewBox="0 0 20 20"><path d="M5 5l10 10M5 15 15 5"/></svg></button></div>'
        f'<div class="quarter-sheet__years">{"".join(year_groups)}</div></div></nav>'
    )


def _quarter_html(
    quarter: QuarterProjection,
    app_assets: tuple[str, ...],
    available_quarters: tuple[str, ...] = (),
    *,
    data_revision: str,
) -> bytes:
    label = html.escape(quarter.quarter)
    season = _SEASONS[label[-2:]]
    sections = (
        (
            "tv",
            "all",
            "电视节目",
            _default_display_records(
                (*quarter.tv_premiere, *quarter.tv_continuing)
            ),
        ),
        (
            "movie",
            "premiere",
            "剧场版",
            _default_display_records(quarter.movie_premiere),
        ),
    )
    rendered = "".join(
        _result_section(mode, kind, title, records)
        for mode, kind, title, records in sections
    )
    counts = {
        "tv": len(quarter.tv_premiere) + len(quarter.tv_continuing),
        "movie": len(quarter.movie_premiere),
        "premiere": len(quarter.tv_premiere) + len(quarter.movie_premiere),
        "continuing": len(quarter.tv_continuing),
    }
    body = (
        _site_header(
            "../index.html",
            "../archive/index.html",
            "../settings/index.html",
            "QUARTER",
            quarter=quarter.quarter,
        )
        + f'<main id="main-content" tabindex="-1" class="quarter-page season-{html.escape(quarter.quarter[-2:])}" '
        f'data-archive-app data-page="quarter" data-quarter="{label}" data-workspace-mode="scope" data-view-mode="grid" '
        f'data-data-url="../data/quarters/{label}.json?v={data_revision}" data-site-root="../" data-cover-preview-rule="{cover_preview_rule_id()}" '
        f'data-count-tv="{counts["tv"]}" data-count-movie="{counts["movie"]}" '
        f'data-count-premiere="{counts["premiere"]}" data-count-continuing="{counts["continuing"]}">'
        '<section class="archive-intro archive-intro--quarter">'
        f'{COAST}<div><p class="quarter-caption" aria-hidden="true">{label[:4]} 年 {season}季</p>'
        f'<p class="archive-intro__summary">{int(label[-2:])} 月新番与续播 · 共 {counts["tv"] + counts["movie"]} 部</p></div>'
        + _quarter_navigation(quarter.quarter, available_quarters)
        + '</section>'
        + '<section class="archive-layout" data-quarter-layout>'
        '<section class="master-pane" aria-label="Quarter results">'
        + _browse_controls(quarter=True)
        + '<p class="results-summary" data-results-summary></p>'
        f'<div class="results-sections" data-list-sections>{rendered}</div>'
        + _empty_results()
        + '<nav class="pager" data-pager aria-label="结果分页"></nav></section>'
        '<aside class="workspace" data-workspace aria-live="polite">'
        '<section class="workspace-panel workspace-panel--scope" data-scope-panel></section>'
        '<section class="workspace-panel" id="detail-panel" data-detail-panel hidden></section>'
        '<section class="workspace-panel" id="filter-panel" data-filter-panel hidden></section>'
        '</aside></section></main>'
        + _BROWSE_FOOTER
    )
    return _page(
        f"{quarter.quarter} · Bangumi Side B｜MyKr",
        body,
        "../",
        app_assets,
        body_class=f"season-{quarter.quarter[-2:]}",
        data_attrs={"data-page": "quarter"},
    )


def _default_display_records(
    records: tuple[SubjectProjection, ...],
) -> tuple[SubjectProjection, ...]:
    """Match the runtime score-desc order for the static first frame."""
    return tuple(sorted(records, key=_default_display_sort_key))


def _default_display_sort_key(
    item: SubjectProjection,
) -> tuple[bool, float, bool, int, bool, str, int, str]:
    score_missing = item.rating_score is None
    score = 0.0 if score_missing else -item.rating_score
    count_missing = item.rating_count is None
    count = 0 if count_missing else -item.rating_count
    air_missing = item.air_date is None
    air_date = "" if air_missing else item.air_date
    record_key = (
        f"{item.subject_id}@{item.quarter}@{item.appearance_kind}"
    )
    return (
        score_missing,
        score,
        count_missing,
        count,
        air_missing,
        air_date,
        item.subject_id,
        record_key,
    )


def _result_section(
    mode: str,
    kind: str,
    title: str,
    records: tuple[SubjectProjection, ...],
) -> str:
    rows = "".join(_subject_row(item, index + 1) for index, item in enumerate(records))
    return (
        f'<section class="result-section" data-list-section="{mode}" '
        f'data-appearance-section="{kind}"><header class="result-section__header">'
        f'<p class="result-section__code">{mode.upper()} / {kind.upper()}</p>'
        f'<h2>{html.escape(title)}</h2><span data-section-count>{len(records):02d}</span>'
        f'</header><div class="result-list" data-list>{rows}</div></section>'
    )


def _subject_row(item: SubjectProjection | Mapping[str, object], sequence: int) -> str:
    if isinstance(item, SubjectProjection):
        value = item.to_dict()
        value["id"] = item.subject_id
        value["media"] = item.media_format
        value["appearance"] = item.appearance_kind
        value["quarter"] = item.quarter
        cover = item.cover_url
    else:
        value = dict(item)
        cover = value.get("cover") or value.get("cover_url")
    subject_id = int(value.get("id") or value.get("subject_id") or 0)
    media = str(value.get("media") or value.get("media_format") or "TV").upper()
    appearance = str(value.get("appearance") or value.get("appearance_kind") or "premiere")
    quarter = str(value.get("quarter") or "")
    preferred = str(value.get("preferred_title") or "")
    original = str(value.get("original_title") or "")
    aliases = value.get("aliases") if isinstance(value.get("aliases"), list) else []
    source = str(value.get("source") or "unknown")
    source_label = "来源未知" if source == "unknown" else source
    tags = value.get("allowed_tags") if isinstance(value.get("allowed_tags"), list) else []
    search = " ".join([preferred, original, *(str(alias) for alias in aliases), str(subject_id)])
    tag_value = "|".join(str(tag) for tag in tags)
    record_key = "@".join((str(subject_id), quarter, appearance))
    score = value.get("score", value.get("rating_score"))
    score_label = "—" if score is None else f"{float(score):.1f}"
    rating_count = value.get("rating_count")
    votes = f"{rating_count} 人" if rating_count is not None else ""
    count_html = f"{html.escape(votes)}<span>评分</span>" if votes else ""
    air_date = str(value.get("air_date") or "")
    grid_air_date = (
        air_date[5:]
        if isinstance(item, SubjectProjection) and len(air_date) >= 10
        else air_date[2:]
        if len(air_date) >= 10
        else air_date
    )
    cover_html = _cover_markup(cover, sequence, subject_id)
    appearance_badge = (
        '<span class="subject-row__appearance-badge" '
        'data-appearance-badge="continuing">续播</span>'
        if appearance == "continuing"
        else ""
    )
    tags_html = "".join(f'<span class="tag">{html.escape(str(tag))}</span>' for tag in tags[:2])
    facts = " · ".join(filter(None, (
        "剧场版" if media == "MOVIE" else media,
        f"{value.get('episode_count')}话" if value.get("episode_count") else "",
        source_label,
    )))
    occurrence = quarter if not isinstance(item, SubjectProjection) else ""
    season = _SEASONS.get(occurrence[-2:])
    label = f"{occurrence[:4]} {season}季" if season else occurrence
    when = (
        f'<span class="subject-row__meta-full">{html.escape(air_date)}</span>'
        f'<span class="subject-row__meta-grid" aria-hidden="true">{html.escape(grid_air_date)}</span>'
        if air_date else ""
    )
    if label:
        when += f'<span class="subject-row__season">{html.escape(label)}</span>'
    if when:
        when = f'<span class="subject-row__when">{when}</span>'
    date_label = "上映" if media == "MOVIE" else "首播"
    description = "，".join(filter(None, (
        label, "续播" if appearance == "continuing" else "",
        facts, f"{date_label} {air_date}" if air_date else "",
        f"原名 {original}" if original and original != preferred else "",
        f"{score_label} 分" if score is not None else "",
        f"{votes}评分" if votes and score is not None else "",
    )))
    return (
        f'<article class="subject-row" role="listitem" data-subject-id="{subject_id}" '
        f'data-record-key="{html.escape(record_key, quote=True)}" data-media="{media.lower()}" '
        f'data-appearance="{html.escape(appearance, quote=True)}" '
        f'data-search-text="{html.escape(search, quote=True)}" data-source="{html.escape(source, quote=True)}" '
        f'data-tags="{html.escape(tag_value, quote=True)}" data-air-date="{html.escape(air_date, quote=True)}" '
        f'data-score="{html.escape(str(score if score is not None else ""), quote=True)}" '
        f'data-rating-count="{html.escape(str(rating_count if rating_count is not None else ""), quote=True)}" '
        f'data-quarter="{html.escape(quarter, quote=True)}">'
        f'<button type="button" class="subject-row__open" data-open-subject '
        f'aria-label="打开 {html.escape(preferred)}" aria-controls="detail-panel" '
        f'aria-description="{html.escape(description, quote=True)}" '
        f'aria-expanded="false">'
        f'<span class="subject-row__sequence" aria-hidden="true">{sequence:03d}</span>'
        f'{cover_html}<span class="subject-row__content"><strong class="subject-row__title">'
        f'{html.escape(preferred)}</strong>{appearance_badge}'
        f'<span class="subject-row__original">{html.escape(original)}</span>'
        f'<span class="subject-row__meta">'
        f'<span class="subject-row__facts">{html.escape(facts)}</span>{when}</span>'
        f'<span class="subject-row__tags">{tags_html}</span></span>'
        f'<span class="subject-row__score"><b>{score_label}</b>'
        f'<small>{count_html}</small></span>'
        f'</button></article>'
    )


def _cover_markup(cover: object, sequence: int, subject_id: int) -> str:
    if not cover:
        return '<span class="subject-row__cover subject-row__cover--missing" aria-label="缺少封面"><span>暂无封面</span></span>'
    original = str(cover)
    path = cover_preview_path(original) or original
    fallback = (
        f' data-cover-fallback="../{html.escape(original, quote=True)}"'
        if path != original else ""
    )
    loading = "eager" if sequence <= 10 else "lazy"
    return (
        '<span class="subject-row__cover"><img width="52" height="74" '
        f'loading="{loading}" decoding="async" src="../{html.escape(path, quote=True)}" '
        f'alt="" data-cover-subject="{subject_id}"{fallback}></span>'
    )


def _update_notice() -> str:
    return (
        '<aside class="pwa-update-notice" data-pwa-update-notice hidden aria-live="polite">'
        '<button type="button" data-update-toggle aria-haspopup="dialog" aria-controls="site-updates">'
        '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" '
        'stroke-linecap="round" stroke-linejoin="round" stroke-width="2">'
        '<path d="M20 11a8 8 0 1 0-2.3 6M20 5v6h-6M12 16V8m-3 3 3-3 3 3"/></svg>'
        '<span data-update-label>更新</span></button>'
        '<dialog id="site-updates" class="update-dialog" data-update-dialog aria-labelledby="updates-title">'
        '<div class="update-dialog__bar"><h2 id="updates-title">可用更新</h2>'
        '<button type="button" data-update-close aria-label="关闭更新" autofocus>×</button></div>'
        '<section data-pwa-app-update hidden><h3>应用更新</h3>'
        '<p>刷新后启用新版界面，保留已下载的季度。</p>'
        '<button type="button" class="button" data-pwa-refresh>刷新应用</button>'
        '<p data-app-update-status role="status"></p></section>'
        '<section data-quarter-online-update hidden><h3>本季度有新内容</h3>'
        '<p>在此页查看线上新版，保留本机已下载的版本。</p>'
        '<button type="button" class="button button--ink" data-quarter-refresh>查看更新</button>'
        '<p data-quarter-update-status role="status"></p></section>'
        '</dialog></aside>'
    )


def _site_header(
    home_href: str,
    archive_href: str,
    settings_href: str,
    code: str,
    *,
    quarter: str | None = None,
) -> str:
    def current(section: str) -> str:
        return ' aria-current="page"' if code == section else ""

    def menu_item(href: str, label: str, path: str, section: str = "") -> str:
        active = current(section) if section else ""
        return (
            f'<a href="{html.escape(href, quote=True)}" tabindex="0"{active}>'
            f'<svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24">'
            f'<path d="{path}"/></svg>{label}</a>'
        )

    menu_links = "".join((
        menu_item(
            archive_href, "档案",
            "M3 4h5v16H3ZM8 4h5v16H8ZM15 5l4-1 3 15-4 1Z", "ARCHIVE",
        ),
        menu_item(
            settings_href, "离线与设置",
            "M3 7h4m6 0h8M3 17h9m6 0h3"
            "M13 7a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM18 17a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z",
            "SETTINGS",
        ),
        menu_item(
            settings_href + "#settings-changelog-title", "更新日志",
            "M3 5v5h5M3.5 10a8.8 8.8 0 1 1 .5 6M12 7v5l3.5 2",
        ),
        menu_item(
            settings_href + "#settings-app-title", "关于",
            "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 7.8v.2M11 11.5h1v5h1",
        ),
    ))

    offline = ""
    if quarter:
        offline = (
            f'<section class="mobile-menu__offline" data-mobile-quarter-offline '
            f'data-quarter="{html.escape(quarter, quote=True)}" '
            'aria-label="季度离线状态"><div class="mobile-menu__state">'
            '<strong>本季离线</strong>'
            '<p data-mobile-quarter-offline-status id="quarter-offline-status" '
            'role="status" tabindex="-1">读取中…</p></div>'
            '<div class="mobile-menu__actions" '
            'data-mobile-quarter-offline-actions></div></section>'
        )
    return (
        '<header class="site-header"><div class="site-header__brand">'
        f'<a class="brand" href="{html.escape(home_href, quote=True)}" aria-label="Bangumi Side B">'
        f'{MARK}<span class="brand__name">Bangumi Side B</span></a>'
        f'{_update_notice()}'
        '<nav class="site-nav" aria-label="主导航">'
        f'<a href="{html.escape(home_href, quote=True)}"{current("QUARTER")}>季度</a>'
        f'<a href="{html.escape(archive_href, quote=True)}"{current("ARCHIVE")}>档案</a>'
        f'<a href="{html.escape(settings_href, quote=True)}"{current("SETTINGS")}>设置</a></nav>'
        '<button type="button" class="mobile-menu-toggle" data-mobile-menu-toggle '
        'aria-expanded="false" aria-controls="mobile-menu" aria-label="菜单">'
        '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round"><path d="M4 8h16"/>'
        '<path d="M4 16h16"/></svg></button>'
        '<div class="mobile-menu" id="mobile-menu" data-mobile-menu '
        'data-menu-open="false" popover="auto">'
        '<nav class="mobile-menu__links" aria-label="次级导航">'
        f'{menu_links}</nav>{offline}</div></div></header>'
    )


def _page(
    title: str,
    body: str,
    prefix: str,
    app_assets: tuple[str, ...],
    *,
    body_class: str = "",
    data_attrs: Mapping[str, str] | None = None,
) -> bytes:
    css_href, js_href, pwa_href = (prefix + path for path in app_assets)
    attributes = "".join(
        f' {key}="{html.escape(value, quote=True)}"'
        for key, value in (data_attrs or {}).items()
    )
    class_attr = f' class="{html.escape(body_class, quote=True)}"' if body_class else ""
    content = (
        "<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        f'<meta name="theme-color" content="{_THEME_COLOR}">'
        f"<title>{html.escape(title)}</title>"
        f'<link rel="manifest" href="{prefix}manifest.webmanifest">'
        f'<link rel="icon" href="{prefix}icons/favicon.svg" type="image/svg+xml">'
        '<script>(function(){var theme;try{theme=localStorage.getItem("bsb-theme");'
        'var mode=localStorage.getItem("bsb-browse-view-mode");'
        'if(mode==="grid"||mode==="list")document.documentElement.dataset.browseViewMode=mode;'
        '}catch(_){}'
        'var dark=theme==="dark"||(theme!=="light"&&matchMedia("(prefers-color-scheme: dark)").matches);'
        'document.documentElement.dataset.theme=dark?"dark":"light";'
        'if(dark)document.querySelector("meta[name=theme-color]").content="#10121b";'
        '})();</script>'
        f'<link rel="stylesheet" href="{css_href}"></head>'
        f"<body{class_attr}{attributes}>"
        '<a class="skip-link" href="#main-content">跳到主要内容</a>'
        f"{body}"
        f'<script src="{js_href}" defer></script>'
        f'<script src="{pwa_href}" defer></script>'
        "</body></html>"
    )
    return content.encode("utf-8")


def _blocked_quarters(facts: ArchiveFacts) -> tuple[str, ...]:
    reviews = {item.label for item in facts.review_quarters}
    return tuple(
        sorted(
            quarter.label
            for quarter, state in facts.sync_states
            if state.facts_status != "complete" or quarter.label in reviews
        )
    )


def _merge_retained_state(
    current: BuildState,
    previous: BuildState | None,
    retained: tuple[str, ...],
    years: tuple[YearCatalogProjection, ...],
    archive: ArchiveIndexProjection,
) -> BuildState:
    quarter_values = dict(current.quarters)
    statuses = dict(current.quarter_status)
    if previous is not None:
        for label in retained:
            if label in previous.quarters:
                quarter_values[label] = previous.quarters[label]
                statuses[label] = "retained"
    return replace(
        current,
        quarters=quarter_values,
        years={str(item.year): item.fingerprint for item in years},
        archive=archive.fingerprint,
        quarter_status=statuses,
    )


def _read_site_json(path: Path) -> dict[str, object]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _reused_spec(
    relative: str,
    previous_artifacts: Mapping[str, str],
    previous_sizes: Mapping[str, int],
) -> ArtifactSpec:
    return ArtifactSpec(
        relative,
        previous_artifacts.get(relative),
        previous_sizes.get(relative),
        "retained",
        None,
    )


__all__ = [
    "BuildBlocked",
    "BuildError",
    "SiteBuildRun",
    "UnifiedSiteBuilder",
]
