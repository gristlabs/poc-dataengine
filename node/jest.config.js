/** @type {import('ts-jest').JestConfigWithTsJest} */
module.exports = {
  "transform": {
    "^.+\\.ts?$": [ 
      "esbuild-jest", 
      { 
        sourcemap: true,
        loaders: {
          '.spec.ts': 'tsx'
        }
      } 
    ]
  },
  testEnvironment: 'node',
};
