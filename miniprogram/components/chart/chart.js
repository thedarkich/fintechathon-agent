// A chart from the bank (backend/app/charts.py): every figure, label and bar length comes worked out, so this only
// draws blocks. No chart library: it stays small, follows 长辈模式's larger text, and works on every phone.
Component({
  properties: {
    spec: { type: Object, value: null },
    senior: { type: Boolean, value: false }
  }
})
