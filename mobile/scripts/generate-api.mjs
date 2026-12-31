/**
 * Writes `src/api/schema.generated.ts` from `docs/openapi.json`.
 *
 * One source gives both the TypeScript types and the runtime checks, so they
 * cannot drift apart. An unknown JSON Schema feature stops the script instead
 * of being skipped. Run with `--check` to fail when the committed file is old.
 */
import { readFileSync, writeFileSync } from 'node:fs';

import { format, resolveConfig } from 'prettier';

const SOURCE = new URL('../../docs/openapi.json', import.meta.url);
const TARGET = new URL('../src/api/schema.generated.ts', import.meta.url);

const IGNORED = new Set(['title', 'description', 'default', 'writeOnly', 'required']);
const FORMATS = {
  'date-time': 'z.iso.datetime()',
  date: 'z.iso.date()',
  uuid: 'z.guid()',
  password: 'z.string()',
};

const identifier = (name) => name.replace(/[^A-Za-z0-9]/g, '');
const refName = (ref) => ref.replace('#/components/schemas/', '');

function referencesIn(node, found = new Set()) {
  if (node === null || typeof node !== 'object') return found;
  if (typeof node.$ref === 'string') found.add(refName(node.$ref));
  Object.values(node).forEach((child) => referencesIn(child, found));
  return found;
}

function reachableFrom(names, schemas) {
  const reached = new Set();
  const visit = (name) => {
    if (reached.has(name)) return;
    reached.add(name);
    referencesIn(schemas[name]).forEach(visit);
  };
  names.forEach(visit);
  return reached;
}

/** Every schema after the schemas it uses. */
function inDependencyOrder(schemas) {
  const ordered = new Set();
  const visit = (name, path) => {
    if (path.includes(name)) throw new Error(`recursive schema: ${[...path, name].join(' > ')}`);
    if (ordered.has(name)) return;
    [...referencesIn(schemas[name])].sort().forEach((used) => visit(used, [...path, name]));
    ordered.add(name);
  };
  Object.keys(schemas)
    .sort()
    .forEach((name) => visit(name, []));
  return [...ordered];
}

function take(schema, handled) {
  const unknown = Object.keys(schema).filter((key) => !handled.includes(key) && !IGNORED.has(key));
  if (unknown.length > 0) throw new Error(`unsupported schema keywords: ${unknown.join(', ')}`);
}

function numberCode(schema, base) {
  take(schema, ['type', 'minimum', 'maximum', 'exclusiveMinimum']);
  let code = base;
  if (schema.minimum !== undefined) code += `.min(${schema.minimum})`;
  if (schema.maximum !== undefined) code += `.max(${schema.maximum})`;
  if (schema.exclusiveMinimum !== undefined) code += `.gt(${schema.exclusiveMinimum})`;
  return code;
}

function stringCode(schema) {
  take(schema, ['type', 'format', 'minLength', 'maxLength', 'pattern']);
  if (schema.format !== undefined && !(schema.format in FORMATS)) {
    throw new Error(`unsupported format: ${schema.format}`);
  }
  let code = schema.format === undefined ? 'z.string()' : FORMATS[schema.format];
  if (schema.minLength !== undefined) code += `.min(${schema.minLength})`;
  if (schema.maxLength !== undefined) code += `.max(${schema.maxLength})`;
  if (schema.pattern !== undefined) code += `.regex(new RegExp(${JSON.stringify(schema.pattern)}))`;
  return code;
}

function arrayCode(schema, isResponse) {
  take(schema, ['type', 'items', 'minItems', 'maxItems']);
  let code = `z.array(${codeFor(schema.items, isResponse)})`;
  if (schema.minItems !== undefined) code += `.min(${schema.minItems})`;
  if (schema.maxItems !== undefined) code += `.max(${schema.maxItems})`;
  return code;
}

/**
 * The server always sends fields that have a default, but the document marks
 * them as optional. They are required here in responses and optional in requests.
 */
function objectCode(schema, isResponse) {
  take(schema, ['type', 'properties', 'additionalProperties']);
  const required = new Set(schema.required ?? []);
  const fields = Object.entries(schema.properties ?? {}).map(([name, value]) => {
    const optional = !isResponse && !required.has(name) ? '.optional()' : '';
    return `${JSON.stringify(name)}: ${codeFor(value, isResponse)}${optional},`;
  });
  return `z.object({${fields.join('\n')}})`;
}

function codeFor(schema, isResponse) {
  if (schema.$ref) return identifier(refName(schema.$ref));
  if (schema.anyOf) {
    take(schema, ['anyOf']);
    return `z.union([${schema.anyOf.map((option) => codeFor(option, isResponse)).join(', ')}])`;
  }
  if ('const' in schema) return `z.literal(${JSON.stringify(schema.const)})`;
  if (schema.enum) return `z.enum(${JSON.stringify(schema.enum)})`;
  switch (schema.type) {
    case 'object':
      return objectCode(schema, isResponse);
    case 'array':
      return arrayCode(schema, isResponse);
    case 'string':
      return stringCode(schema);
    case 'integer':
      return numberCode(schema, 'z.int()');
    case 'number':
      return numberCode(schema, 'z.number()');
    case 'boolean':
      take(schema, ['type']);
      return 'z.boolean()';
    case 'null':
      return 'z.null()';
    default:
      throw new Error(`unsupported type: ${schema.type}`);
  }
}

function generate(document) {
  const { schemas } = document.components;
  const operations = Object.values(document.paths).flatMap((path) => Object.values(path));
  const responses = reachableFrom(
    operations.flatMap((operation) => [...referencesIn(operation.responses)]),
    schemas,
  );
  const parts = inDependencyOrder(schemas).map((name) => {
    const code = codeFor(schemas[name], responses.has(name));
    const id = identifier(name);
    return `export const ${id} = ${code};\nexport type ${id} = z.infer<typeof ${id}>;\n`;
  });
  return [
    '// Generated from docs/openapi.json by `npm run api:generate`. Do not edit.',
    "import { z } from 'zod';\n",
    ...parts,
  ].join('\n');
}

const options = await resolveConfig(TARGET);
const output = await format(generate(JSON.parse(readFileSync(SOURCE, 'utf8'))), {
  ...options,
  parser: 'typescript',
});

if (process.argv.includes('--check')) {
  if (readFileSync(TARGET, 'utf8') !== output) {
    console.error('src/api/schema.generated.ts is out of date. Run: npm run api:generate');
    process.exit(1);
  }
} else {
  writeFileSync(TARGET, output);
}
