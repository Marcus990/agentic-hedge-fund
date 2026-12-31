const preset = require('jest-expo/jest-preset');

module.exports = {
  preset: 'jest-expo',
  testMatch: ['**/*.test.ts', '**/*.test.tsx'],
  clearMocks: true,
  // Removed together with the packages, unlike the default folder shared by all projects.
  cacheDirectory: '<rootDir>/node_modules/.cache/jest',
  collectCoverageFrom: ['src/**/*.{ts,tsx}', '!src/**/__tests__/**', '!src/testing/**'],
  // @noble packages are ES modules, which Jest can only load after a transform.
  transformIgnorePatterns: preset.transformIgnorePatterns.map((pattern) =>
    pattern.replace('|expo|', '|expo|@noble|'),
  ),
};
