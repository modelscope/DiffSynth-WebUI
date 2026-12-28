// Read WebUI layouts on stdin. Use the project's TypeScript and its actual example generator.
const fs = require("node:fs");
const path = require("node:path");
const { execFileSync } = require("node:child_process");

const frontend = path.resolve("training_ui/nextjs_app/frontend");
const ts = require(path.join(frontend, "node_modules/typescript"));
const page = path.join(frontend, "src/app/tasks/new/page.tsx");
const source = ts.createSourceFile(page, fs.readFileSync(page, "utf8"), ts.ScriptTarget.Latest);
const labels = source.statements.filter(ts.isVariableStatement)
  .flatMap(s => s.declarationList.declarations)
  .find(d => d.name.getText(source) === "MODEL_FAMILY_LABELS")?.initializer;
if (!labels || !ts.isObjectLiteralExpression(labels)) throw Error("Cannot locate MODEL_FAMILY_LABELS");
const families = Object.fromEntries(labels.properties.filter(ts.isPropertyAssignment)
  .map(p => [p.name.text, p.initializer.text]));

const out = process.argv[2];
if (!out) throw Error("Run check_recipes.py --frontend from the WebUI root");
execFileSync(process.execPath, [
  path.join(frontend, "node_modules/typescript/bin/tsc"),
  "src/features/datasets/schema.ts", "--target", "es2020", "--module", "commonjs",
  "--skipLibCheck", "--outDir", out,
], { cwd: frontend, stdio: ["ignore", 2, 2] });
const { exampleRecord } = require(path.join(out, "schema.js"));
const layouts = JSON.parse(fs.readFileSync(0, "utf8"));
const examples = layouts.map(layout => [exampleRecord(layout), exampleRecord(layout, true)]);
process.stdout.write(JSON.stringify({ families, examples }));
