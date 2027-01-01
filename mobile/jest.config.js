const preset = require('jest-expo/jest-preset');

// Times are shown in local time, so tests need the same zone everywhere.
process.env.TZ = 'America/Toronto';

module.exports = {
  preset: 'jest-expo',
  // Loads the version of the animation library that works without a phone.
  resolver: 'react-native-reanimated/jest/resolver',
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
