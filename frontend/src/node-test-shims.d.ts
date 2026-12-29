// Minimal Node typings for tests that read files from disk.
// The frontend has no @types/node (browser app); remove this file
// if @types/node is ever added, to avoid duplicate declarations.
declare module 'node:fs' {
  export function readFileSync(path: string, encoding: string): string
}
declare module 'node:path' {
  export function join(...parts: string[]): string
}
declare const process: { cwd(): string }
