// Helper for tools/map_prior_fields.py: fills every text field of a fillable IRS PDF with a token "Q<i>Q"
// so pdftotext shows which printed line each field sits on. Writes <out>.pdf and <out>.json (index, kind, name).
import fs from 'node:fs'
import { PDFDocument, PDFTextField, PDFCheckBox } from 'pdf-lib'
const [src, out] = process.argv.slice(2)
const doc = await PDFDocument.load(fs.readFileSync(src), { ignoreEncryption: true })
const map = []
doc.getForm().getFields().forEach((f, i) => {
  if (f instanceof PDFTextField) { try { f.setMaxLength(undefined) } catch {} f.setText(`Q${i}Q`); map.push([i, 'T', f.getName()]) }
  else if (f instanceof PDFCheckBox) map.push([i, 'C', f.getName()])
})
fs.writeFileSync(out + '.pdf', await doc.save())
fs.writeFileSync(out + '.json', JSON.stringify(map))
