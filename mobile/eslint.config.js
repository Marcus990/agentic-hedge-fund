const { defineConfig } = require('eslint/config');
const expoConfig = require('eslint-config-expo/flat');
const tsParser = require('@typescript-eslint/parser');
const tsPlugin = require('@typescript-eslint/eslint-plugin');

module.exports = defineConfig([
  { ignores: ['.expo/', 'dist/'] },
  ...expoConfig,
  { files: ['scripts/*.mjs'], languageOptions: { globals: { URL: 'readonly' } } },
  { files: ['eslint.config.js'], languageOptions: { globals: { __dirname: 'readonly' } } },
  {
    files: ['src/**/*.{ts,tsx}'],
    languageOptions: {
      parser: tsParser,
      parserOptions: { projectService: true, tsconfigRootDir: __dirname },
    },
    plugins: { '@typescript-eslint': tsPlugin },
    rules: {
      // Logs can end up in system diagnostics, and any value here may be personal.
      'no-console': 'error',
      // A schema and its type share one name on purpose, and the compiler checks the rest.
      '@typescript-eslint/no-redeclare': 'off',
      '@typescript-eslint/no-explicit-any': 'error',
      '@typescript-eslint/no-floating-promises': 'error',
      '@typescript-eslint/no-misused-promises': 'error',
      '@typescript-eslint/switch-exhaustiveness-check': 'error',
      '@typescript-eslint/consistent-type-imports': 'error',
    },
  },
]);
