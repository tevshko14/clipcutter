import React from 'react'

const TIKTOK = 'M12.525.02c1.31-.02 2.61-.01 3.91-.02.08 1.53.63 3.09 1.75 4.17 1.12 1.11 2.7 1.62 4.24 1.79v4.03c-1.44-.05-2.89-.35-4.2-.97-.57-.26-1.1-.59-1.62-.93-.01 2.92.01 5.84-.02 8.75-.08 1.4-.54 2.79-1.35 3.94-1.31 1.92-3.58 3.17-5.91 3.21-1.43.08-2.86-.31-4.08-1.03-2.02-1.19-3.44-3.37-3.65-5.71-.02-.5-.03-1-.01-1.49.18-1.9 1.12-3.72 2.58-4.96 1.66-1.44 3.98-2.13 6.15-1.72.02 1.48-.04 2.96-.04 4.44-.99-.32-2.15-.23-3.02.37-.63.41-1.11 1.04-1.36 1.75-.21.51-.15 1.07-.14 1.61.24 1.64 1.82 3.02 3.5 2.87 1.12-.01 2.19-.66 2.77-1.61.19-.33.4-.67.41-1.06.1-1.79.06-3.57.07-5.36.01-4.03-.01-8.05.02-12.07z'
const X = 'M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z'

const DRAW = {
  YouTube: <><rect width="24" height="24" rx="6" fill="#FF0033" /><path d="M9.5 7.6v8.8l7.4-4.4z" fill="#fff" /></>,
  Instagram: (
    <>
      <defs>
        <linearGradient id="insta-logo" x1="2" y1="24" x2="22" y2="0" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#FEC53A" /><stop offset=".3" stopColor="#F9572B" /><stop offset=".6" stopColor="#D92D8A" /><stop offset="1" stopColor="#7A3BDB" />
        </linearGradient>
      </defs>
      <rect width="24" height="24" rx="6" fill="url(#insta-logo)" />
      <rect x="5.2" y="5.2" width="13.6" height="13.6" rx="4.2" fill="none" stroke="#fff" strokeWidth="1.7" />
      <circle cx="12" cy="12" r="3.3" fill="none" stroke="#fff" strokeWidth="1.7" /><circle cx="15.9" cy="8.1" r="1" fill="#fff" />
    </>
  ),
  TikTok: (
    <>
      <rect width="24" height="24" rx="6" fill="#000" />
      {[[4.5, 4.4, '#25F4EE'], [5.5, 5.2, '#FE2C55'], [5, 4.8, '#fff']].map(([x, y, fill]) => <path key={fill} d={TIKTOK} fill={fill} transform={`translate(${x} ${y}) scale(.6)`} />)}
    </>
  ),
  X: <><rect width="24" height="24" rx="6" fill="#000" /><path d={X} fill="#fff" transform="translate(5.2 5.2) scale(.567)" /></>,
}

/** The app's logo, for a quick look. The name always stands next to it, so it says nothing to a screen reader. */
export function AppLogo({ app, size = 18, className = '' }) {
  if (!DRAW[app]) return null
  return <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden="true" className={`shrink-0 rounded-[25%] shadow-[0_0_0_1px_var(--border-strong)] ${className}`}>{DRAW[app]}</svg>
}
