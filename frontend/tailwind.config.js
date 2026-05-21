/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        // Obsidian & Electric Violet Theme Palette
        'bg-primary': '#0A0A0F',
        'bg-secondary': '#12121A',
        'bg-card': '#1A1A26',
        'accent': '#6C63FF',      // Electric Violet
        'accent-2': '#00D9FF',    // Cyan
        'text-primary': '#F0F0FF',
        'text-muted': '#6B6B8A',
        'success': '#00E5A0',     // Teal green
        'danger': '#FF4D6D'       // Neon pink/red
      },
      fontFamily: {
        sans: ['Inter', 'sans-serif'],
        heading: ['Sora', 'sans-serif'],
        mono: ['JetBrains Mono', 'monospace']
      },
      boxShadow: {
        'premium': '0 0 50px -12px rgba(108, 99, 255, 0.15)',
        'premium-cyan': '0 0 50px -12px rgba(0, 217, 255, 0.15)',
        'glow': '0 0 15px rgba(108, 99, 255, 0.4)',
        'glow-cyan': '0 0 15px rgba(0, 217, 255, 0.4)'
      },
      animation: {
        'pulse-slow': 'pulse 4s cubic-bezier(0.4, 0, 0.6, 1) infinite',
      }
    },
  },
  plugins: [],
}
