import fs from 'node:fs';
import path from 'node:path';
import JSZip from 'jszip';

const root = process.cwd();
const pluginDir = path.join(root, 'sketchup-plugin');
const outDir = path.join(root, 'public', 'plugins');
fs.mkdirSync(outDir, { recursive: true });

const zip = new JSZip();
zip.file(
  'site_survey_importer.rb',
  fs.readFileSync(path.join(pluginDir, 'site_survey_importer.rb'))
);
zip.file(
  'site_survey_importer/main.rb',
  fs.readFileSync(path.join(pluginDir, 'site_survey_importer', 'main.rb'))
);

const buf = await zip.generateAsync({ type: 'nodebuffer', compression: 'DEFLATE' });
const outFile = path.join(outDir, 'SiteSurveyImporter.rbz');
fs.writeFileSync(outFile, buf);
console.log(`Packed SketchUp plugin -> ${outFile} (${buf.length} bytes)`);
