// Minimal flat config: parse TS/TSX and catch obvious errors.
// Type safety is gated separately by `npm run typecheck`.
import tsParser from '@typescript-eslint/parser'

export default [
  {
    files: ['src/**/*.{ts,tsx}'],
    languageOptions: {
      parser: tsParser,
      ecmaVersion: 2022,
      sourceType: 'module',
      parserOptions: { ecmaFeatures: { jsx: true } },
    },
    rules: {},
  },
  { ignores: ['dist/**', 'node_modules/**'] },
]
