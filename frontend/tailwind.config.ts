import type { Config } from "tailwindcss";

const token = (name: string) => `var(--${name})`;

const config: Config = {
  content: ["./app/**/*.tsx", "./components/**/*.tsx"],
  theme: {
    extend: {
      colors: {
        page: token("page"),
        card: token("card"),
        soft: token("soft"),
        line: token("line"),
        ink: token("ink"),
        dim: token("dim"),
        accent: token("accent"),
        "on-accent": token("on-accent"),
        good: token("good"),
        "good-soft": token("good-soft"),
        bad: token("bad"),
        "bad-soft": token("bad-soft"),
        warn: token("warn"),
        "warn-soft": token("warn-soft"),
      },
    },
  },
  plugins: [],
};
export default config;
