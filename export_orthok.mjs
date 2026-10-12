// Run with the bundled Node runtime; artifact-tool is provided by the workspace.
import fs from 'node:fs/promises';
import path from 'node:path';
import {Workbook, SpreadsheetFile} from '@oai/artifact-tool';

const input = path.resolve(process.argv[2] || 'data/orthok');
const output = path.resolve(process.argv[3] || 'outputs/orthok-pilot');
const read = async name => JSON.parse(await fs.readFile(path.join(input, name), 'utf8'));
const results = await read('results.json');
const stats = await read('statistics.json');
const directory = await read('directories.json');
const wb = Workbook.create();
const plain = value => {
  const text = typeof value === 'object' ? JSON.stringify(value) : value ?? 'UNKNOWN';
  return typeof text === 'string' && /^[=+@]/.test(text) ? "'" + text : text;
};
function table(name, headers, data, widths = []) {
  const s = wb.worksheets.add(name);
  s.showGridLines = false;
  const rows = [headers, ...data.map(r => r.map(plain))];
  const range = s.getRangeByIndexes(0, 0, rows.length, headers.length);
  range.values = rows;
  range.format.font = {name: 'Arial', size: 10, color: '#202A35'};
  range.format.verticalAlignment = 'top';
  range.format.wrapText = true;
  range.format.columnWidth = 22;
  s.getRangeByIndexes(0, 0, 1, headers.length).format = {
    fill: '#243E57', font: {name: 'Arial', size: 10, color: '#FFFFFF', bold: true},
    rowHeight: 32, wrapText: true, verticalAlignment: 'center', horizontalAlignment: 'center'
  };
  widths.forEach((w, i) => s.getRangeByIndexes(0, i, rows.length, 1).format.columnWidth = w);
  for (let i = 1; i < rows.length; i++) {
    const lines = Math.max(...rows[i].map((v, j) => String(v).split('\n').reduce((n, line) => n + Math.max(1, Math.ceil(line.length / ((widths[j] || 22) * 0.95))), 0)));
    s.getRangeByIndexes(i, 0, 1, headers.length).format.rowHeight = Math.min(400, Math.max(30, lines * 13 + 8));
  }
  if (data.length) s.tables.add(range.address, true, name.replace(/[^a-z]/gi, '') + 'Data');
  s.freezePanes.freezeRows(1);
  return s;
}

const summary = wb.worksheets.add('Обзор');
summary.showGridLines = false;
summary.tabColor = '#243E57';
summary.getRange('A2').values = [['Ночные линзы — пилот на 10 клиниках']];
summary.getRange('A2').format.font = {name: 'Arial', size: 15, bold: true};
summary.getRange('A4:B4').values = [['Показатель', 'Количество']];
const labels = {
 input_rows:'Исходных строк', unique_clinics:'Уникальных организаций', excluded_own_company:'Исключено собственных',
 checked:'Проверено в пилоте', YES:'YES', NO:'NO', UNKNOWN:'UNKNOWN', ERROR:'ERROR', found_brand:'Найден бренд',
 found_manufacturer:'Найден производитель', found_price:'Найдена цена', found_production_time:'Срок изготовления',
 found_delivery_time:'Срок доставки', official_source:'Официальное доказательство', instagram:'Доказательство в Instagram',
 reviews:'Доказательство в отзывах', multiple_independent_sources:'Несколько независимых источников', database_discovery:'Обнаружено через базы'
};
const statRows = Object.entries(stats).map(([k,v]) => [labels[k] || k, v]);
summary.getRangeByIndexes(4, 0, statRows.length, 2).values = statRows;
summary.getRange('A4:B4').format = {fill:'#243E57',font:{name:'Arial',color:'#FFFFFF',bold:true}};
summary.getRange('A4:B25').format.rowHeight = 23;
summary.getRange('A4:A25').format.columnWidth = 38;
summary.getRange('B4:B25').format.columnWidth = 16;
summary.getRange('D4').values = [['Как читать результат']];
summary.getRange('D5').values = [['YES может быть историческим подтверждением.']];
summary.getRange('D6').values = [['Актуальность услуги оценивается отдельно.']];
summary.getRange('D7').values = [['UNKNOWN не означает отсутствия услуги.']];
summary.getRange('D8').values = [['Цены и сроки привязаны к цитатам и датам на листе facts.']];
summary.getRange('D9').values = [['search_excerpt — поисковая выдержка, доверие LOW.']];
summary.getRange('D10').values = [['Непроверенные URL и ограничения сохранены в JSON-отчёте.']];
summary.getRange('D4:D10').format.columnWidth = 80;
summary.getRange('D4:D10').format.rowHeight = 24;

const fields = ['clinic_name','city','night_lenses','brand','manufacturer','fitting_available','for_children','for_adults',
 'lens_price','pair_price','fitting_price','diagnostics_price','kit_price','production_time','delivery_time','total_order_time',
 'doctor_name','doctor_specialization','night_lenses_confidence','current_status_confidence','orthokeratology',
 'myopia','astigmatism','myopia_control','lens_in_stock','lens_order_required','manufacturing_country','lens_model',
 'laboratory','distributor','other_indications','additional_information','source_url','additional_sources','evidence_date',
 'evidence_type','evidence_strength','source_category','discovery_method','checked_at','excluded_own_company',
 'research_status','conflicting_fields','clinic_id','input_rows','original_indices'];
const clinics = table('clinics', fields, results.map(r => fields.map(f => r[f])), fields.map((f,i) => i===0?42:i===1?20:/price|time|doctor|brand|manufacturer/.test(f)?32:24));
clinics.getRangeByIndexes(1,2,Math.max(1,results.length),1).conditionalFormats.add('containsText',{text:'UNKNOWN',format:{fill:'#FFF1CC'}});
const sources = results.flatMap(r => r.evidence);
const sourceFields = ['clinic_name','city','source_category','source_type','source_url','source_trust','evidence_strength','text_scope','discovery_method','identity_quote','identity_reason','publisher_id','checked_at'];
table('evidence', sourceFields, sources.map(s => sourceFields.map(f=>s[f])), [38,20,26,22,65,16,22,20,28,75,75,30,30]);
const factFields = ['clinic_name','city','field','value','evidence_date','evidence_type','directness','quote','date_quote','source_url','source_trust'];
table('facts', factFields, sources.flatMap(s => s.facts.map(f => factFields.map(k => f[k] ?? s[k]))), [38,20,26,45,20,22,16,100,40,65,16]);
const directoryFields = ['clinic_name','city','url','contacts','source_url','quote','service_quote','matched_clinic_ids','match_status','excluded_own_company'];
table('directories', directoryFields, directory.organizations.map(r=>directoryFields.map(f=>r[f])), [40,20,55,35,65,90,90,32,30,24]);
wb.recalculate();
await fs.mkdir(output,{recursive:true});
const check = await wb.inspect({kind:'table',range:'clinics!A1:H11',include:'values',tableMaxRows:11,tableMaxCols:8,maxChars:4500});
await fs.writeFile(path.join(output,'inspection.txt'),check.ndjson);
const errors = await wb.inspect({kind:'match',searchTerm:'#REF!|#DIV/0!|#VALUE!|#NAME\\?|#NUM!|#SPILL!',options:{useRegex:true,maxResults:30},maxChars:1500});
console.log(errors.ndjson);
for (const [sheetName,range] of [['Обзор','A1:D24'],['clinics','A1:H5'],['evidence','A1:F4'],['facts','A1:H4'],['directories','A1:D4']]) {
 const image = await wb.render({sheetName,range,scale:1,format:'png'});
 await fs.writeFile(path.join(output,`${sheetName}.png`),new Uint8Array(await image.arrayBuffer()));
}
await (await SpreadsheetFile.exportXlsx(wb)).save(path.join(output,'orthok_pilot.xlsx'));
console.log(`Exported ${results.length} clinics, ${sources.length} sources, ${sources.reduce((n,s)=>n+s.facts.length,0)} facts.`);
