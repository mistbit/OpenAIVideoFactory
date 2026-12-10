export function BrandLogo({ size = 34 }: { size?: number }) {
  return (
    <span
      className="inline-flex shrink-0 items-center justify-center overflow-hidden rounded-[9px] shadow-[0_1px_2px_rgba(15,23,42,0.06),0_3px_10px_rgba(0,122,255,0.12)] dark:shadow-[0_2px_10px_rgba(0,0,0,0.4)]"
      style={{ width: size, height: size }}
      aria-hidden="true"
    >
      <svg
        width={size}
        height={size}
        viewBox="0 0 64 64"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="block h-full w-full"
      >
        <defs>
          <linearGradient id="cue-ui-bg" x1="6" y1="4" x2="58" y2="60" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#FFFFFF" />
            <stop offset="100%" stopColor="#ECF2FF" />
          </linearGradient>
          <linearGradient id="cue-ui-arc" x1="14" y1="14" x2="46" y2="50" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#0A84FF" />
            <stop offset="100%" stopColor="#1D4ED8" />
          </linearGradient>
          <linearGradient id="cue-ui-play" x1="28" y1="22" x2="47" y2="42" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#38BDF8" />
            <stop offset="100%" stopColor="#007AFF" />
          </linearGradient>
        </defs>
        <rect width="64" height="64" rx="16" fill="url(#cue-ui-bg)" />
        <rect x="1" y="1" width="62" height="62" rx="15" stroke="#D5E2FA" strokeWidth="2" />
        <path
          d="M44.5 21.8A16.5 16.5 0 1 0 44.5 42.2"
          stroke="url(#cue-ui-arc)"
          strokeWidth="5"
          strokeLinecap="round"
        />
        <circle cx="46.5" cy="18.5" r="3.2" fill="#38BDF8" />
        <path
          d="M29.2 24.4Q29.2 21.6 31.6 23.1L42.8 30.5Q45.2 32 42.8 33.5L31.6 40.9Q29.2 42.4 29.2 39.6Z"
          fill="url(#cue-ui-play)"
        />
      </svg>
    </span>
  );
}
