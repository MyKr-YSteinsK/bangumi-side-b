"""Decorative vectors embedded in the static HTML, with no network dependencies."""

# ruff: noqa: E501
# One coastal railway landscape, recoloured by the issue's season. The left
# edge dissolves into the title area regardless of the available aspect ratio.
COAST = """
<svg class="coast" viewBox="0 0 640 124" preserveAspectRatio="xMidYMid slice" aria-hidden="true" focusable="false">
  <defs>
    <linearGradient id="sky" x2="0" y2="1">
      <stop stop-color="var(--sky)"/><stop offset=".8" stop-color="var(--mist)"/>
    </linearGradient>
    <linearGradient id="haze">
      <stop stop-color="var(--mast)"/><stop offset="1" stop-color="var(--mast)" stop-opacity="0"/>
    </linearGradient>
    <g id="carriage">
      <rect width="64" height="16" rx="2" fill="#fffdf5"/>
      <path fill="var(--ridge)" d="M0 9h64v3H0zM0 14h64v2H0z"/>
      <path stroke="var(--rail)" stroke-width="5" stroke-dasharray="7 3" d="M3 5.5h58"/>
      <path stroke="#818398" stroke-width="2" d="M8 0h13m20 0h12"/>
    </g>
    <path id="mast" d="M0 0v85M-9 6h18M-6 2v5M6 2v5M-6 15H7M0 28l7-13"/>
  </defs>
  <path fill="url(#sky)" d="M0 0h640v124H0z"/>
  <circle class="sun" fill="#fff9df" cx="400" cy="57" r="32"/>
  <g class="clouds" fill="white" opacity=".86">
    <path d="M116 43h155c-10-5-15-6-30-6-5-11-16-13-23-11-11-23-39-21-48 1-19-5-30 1-34 11z"/>
    <path d="M470 33h170V9c-16-9-44-4-48 9-21-8-36-4-42 5-9-4-30-1-32 5z"/>
    <path d="M290 32h49l-28 2zM356 49h86l-46 2zM233 50h69l-32 2zM462 41h57l-44 1z"/>
  </g>
  <path fill="var(--ridge)" opacity=".5" d="M0 73l118-22 32 6 45-9 64 16 33-9 47 8 46 14 62-17 31 5 42-12 30 6 55-23 35 4v68H0z"/>
  <path fill="var(--ridge)" d="M0 57l145 6 43-6 71 15 48 2 22 6 35 4H0zM434 85l78-19 14 4 31-8 47 1 36-14v38z"/>
  <path fill="var(--water)" d="M0 80h640v44H0z"/>
  <path stroke="#fff" opacity=".73" d="M388 81h24m-29 2h39m-32 3h19m-40 4h61m-38 4h32m-111-6h29m89-4h47m-231 8h35m172-2h39"/>
  <path fill="var(--rail)" d="M0 106l240-6 165 3 235-17v38H0z"/>
  <g transform="translate(226 83) rotate(-1)">
    <use href="#carriage"/><use href="#carriage" x="65"/><use href="#carriage" x="130"/>
    <use href="#carriage" x="195"/>
    <path fill="#ffecc4" d="M257 11h3v2h-3z"/>
    <path stroke="var(--rail)" stroke-width="3" d="M-4 17h273"/>
  </g>
  <g fill="none" stroke="var(--rail)">
    <path stroke-width="1.6" d="M0 20Q133 75 269 46Q411 75 559 21L640 0M269 55Q418 90 559 30L640 6"/>
    <use href="#mast" transform="translate(269 42) scale(.73)" stroke-width="3"/>
    <use href="#mast" transform="translate(559 15) scale(1.2)" stroke-width="3"/>
    <path d="M320 23q5 0 7 3 1-4 6-5m-28 7q3 0 5 2 1-3 4-4m22-12q4 0 6 2 1-3 5-4"/>
  </g>
  <path fill="var(--rail)" d="M484 105l30-12 7-12 8 4 3-9 12 7 8-19 8 7 9-11 18 2 15-12 8 4 14-15 16 4v81H465z"/>
  <path fill="url(#haze)" d="M0 0h265v124H0z"/>
</svg>
"""

MARK = """
<svg viewBox="0 0 36 36" aria-hidden="true" class="brand__mark">
  <rect width="36" height="36" rx="11" fill="currentColor"/>
  <path fill="white" d="M9 8h11a6 6 0 0 1 4.3 10A6 6 0 0 1 20 28H9z"/>
  <path fill="currentColor" d="M14 12h5a2 2 0 0 1 0 4h-5zm0 8h6a2 2 0 0 1 0 4h-6z"/>
  <circle cx="28" cy="8" r="3" fill="#ffbc5c"/>
</svg>
"""
