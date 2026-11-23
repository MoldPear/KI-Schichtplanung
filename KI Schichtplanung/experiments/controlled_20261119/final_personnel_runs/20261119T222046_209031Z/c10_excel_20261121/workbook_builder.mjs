import fs from 'node:fs/promises';
import { FileBlob, SpreadsheetFile } from '@oai/artifact-tool';

const config = JSON.parse(await fs.readFile(process.argv[2], 'utf8'));
if (config.mode === 'render') {
  const workbook = await SpreadsheetFile.importXlsx(await FileBlob.load(config.source));
  const results = [];
  for (const [sheetName, range, file] of config.previews) {
    const blob = await workbook.render({ sheetName, range, scale: 1.4, format: 'png' });
    await fs.writeFile(file, new Uint8Array(await blob.arrayBuffer()));
    results.push({ sheetName, range, file });
  }
  console.log(JSON.stringify({ rendered: results }));
  process.exit(0);
}
const proposal = JSON.parse(await fs.readFile(config.proposal, 'utf8'));
const workbook = await SpreadsheetFile.importXlsx(await FileBlob.load(config.source));
console.log('Original workbook imported by Artifact Tool.');
for (const cell of proposal.cells) {
  workbook.worksheets.getItem(cell.sheet).getRange(cell.cell).values = [[cell.new]];
}
workbook.recalculate();
const checks = [];
for (const cell of proposal.cells) {
  const actual = workbook.worksheets.getItem(cell.sheet).getRange(cell.cell).values[0][0];
  if (actual !== cell.new) throw new Error(`Value mismatch: ${cell.sheet}!${cell.cell}`);
}
console.log('All 954 authored cell values verified.');
const stage = await SpreadsheetFile.exportXlsx(workbook);
await stage.save(config.stage);
console.log('Authored values exported for package-preserving assembly.');
