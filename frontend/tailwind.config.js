/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        canvas: '#0D0F12',
        console: '#15181E',
        elevated: '#1D222B',
        hairline: '#252A34',
        ink: '#ECEFF4',
        muted: '#8E97A8',
        amber: {
          cinema: '#E5A03A',
        },
        tier: {
          l0: '#64748B',
          l1: '#3B82F6',
          l2: '#A78BFA',
          l3: '#22C55E',
        },
      },
    },
  },
  plugins: [],
}
