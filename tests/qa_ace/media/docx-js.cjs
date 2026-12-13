const fs = require('node:fs');
const { Document, Packer, Paragraph, Table, TableRow, TableCell } = require('docx');
const table = new Table({ rows: [new TableRow({children: [
  new TableCell({children: [new Paragraph('Ячейка docx-js')]})]})]});
Packer.toBuffer(new Document({sections:[{children:[new Paragraph('Экспорт docx-js'), table]}]}))
  .then(data => fs.writeFileSync(process.argv[2], data)).catch(err => {console.error(err); process.exitCode=1;});
