import fs from "node:fs";

/** Initialize a new clone without overwriting a database that has local updates. */
export function ensureLocalDatabase(livePath: string, seedPath: string): void {
  if (fs.existsSync(livePath)) return;
  if (!fs.existsSync(seedPath)) {
    throw new Error(`Database seed is missing: ${seedPath}. Run git lfs pull.`);
  }
  try {
    fs.copyFileSync(seedPath, livePath, fs.constants.COPYFILE_EXCL);
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "EEXIST") throw error;
  }
}
