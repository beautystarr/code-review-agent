/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        border: "rgb(51 65 85)",
        input: "rgb(30 41 59)",
        ring: "rgb(96 165 250)",
        background: "rgb(2 6 23)",
        foreground: "rgb(241 245 249)",
        muted: {
          DEFAULT: "rgb(30 41 59)",
          foreground: "rgb(148 163 184)",
        },
      },
    },
  },
  plugins: [],
};
