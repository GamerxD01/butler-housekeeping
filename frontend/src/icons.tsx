// A handful of stroke icons. Decorative, so hidden from screen readers.
const base = {
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 2,
  strokeLinecap: 'round' as const,
  strokeLinejoin: 'round' as const,
  'aria-hidden': true,
  viewBox: '0 0 24 24',
}

export const Chevron = ({ size = 18 }) => (
  <svg {...base} width={size} height={size}><path d="M9 6l6 6-6 6" /></svg>
)
export const Back = ({ size = 20 }) => (
  <svg {...base} width={size} height={size}><path d="M15 6l-6 6 6 6" /></svg>
)
export const Check = ({ size = 18 }) => (
  <svg {...base} strokeWidth={2.5} width={size} height={size}><path d="M5 12l5 5 9-10" /></svg>
)
export const Close = ({ size = 20 }) => (
  <svg {...base} width={size} height={size}><path d="M6 6l12 12M18 6L6 18" /></svg>
)
export const Alert = ({ size = 18 }) => (
  <svg {...base} width={size} height={size}><circle cx="12" cy="12" r="9" /><path d="M12 8v5M12 16.5v.5" /></svg>
)
