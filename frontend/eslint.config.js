import js from "@eslint/js";
import eslintConfigPrettier from "eslint-config-prettier";
import jsxA11y from "eslint-plugin-jsx-a11y";
import globals from "globals";
import tseslint from "typescript-eslint";

// Rendering text as HTML is how XSS enters a chat UI. Model and retrieved text must
// reach the DOM as text or as Markdown through react-markdown (frontend plan 6.7).
const bannedProperties = [
  { property: "innerHTML", message: "Render text as text. Set textContent or use JSX." },
  { property: "outerHTML", message: "Render text as text. Set textContent or use JSX." },
  { property: "insertAdjacentHTML", message: "Render text as text. Use DOM text nodes." },
  { object: "document", property: "write", message: "Not allowed." },
  { object: "document", property: "writeln", message: "Not allowed." },
];

// Import boundaries (frontend plan 2.4). Features compose in src/app, never in each other.
const FEATURES = ["access", "sidebar", "conversation", "composer", "panel"];
const featureBoundaries = FEATURES.map((name) => ({
  files: [`src/features/${name}/**/*.{ts,tsx}`],
  rules: {
    "no-restricted-imports": [
      "error",
      {
        patterns: FEATURES.filter((other) => other !== name).map((other) => ({
          group: [`**/features/${other}/**`],
          message: "Features do not import each other. Compose them in src/app.",
        })),
      },
    ],
  },
}));

export default tseslint.config(
  { ignores: ["dist", "node_modules"] },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ["**/*.{ts,tsx}", "eslint.config.js", "vite.config.ts"],
    languageOptions: { globals: globals.browser },
    plugins: { "jsx-a11y": jsxA11y },
    rules: {
      ...jsxA11y.flatConfigs.recommended.rules,
      "no-eval": "error",
      "no-implied-eval": "error",
      "no-restricted-properties": ["error", ...bannedProperties],
      "no-restricted-syntax": [
        "error",
        {
          selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']",
          message:
            "dangerouslySetInnerHTML is banned. Use react-markdown without raw HTML.",
        },
      ],
    },
  },
  {
    files: ["src/components/ai/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              group: ["**/api/**", "**/features/**"],
              message: "components/ai takes typed props and does no fetching.",
            },
          ],
        },
      ],
    },
  },
  {
    files: ["src/components/ui/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              group: [
                "**/components/ai/**",
                "**/features/**",
                "**/api/**",
                "**/state/**",
                "**/lib/**",
                "**/copy/**",
              ],
              message: "components/ui imports nothing from the product.",
            },
          ],
        },
      ],
    },
  },
  ...featureBoundaries,
  eslintConfigPrettier,
);
