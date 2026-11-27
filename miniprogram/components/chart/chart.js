const { plotParts } = require('./plot')

Component({
  properties: {
    spec: { type: Object, value: null },
    senior: { type: Boolean, value: false }
  },
  data: { parts: [] },
  observers: {
    'spec': function (spec) { this.setData({ parts: plotParts(spec && spec.parts) }) }
  },
  methods: {
    onAction(e) { this.triggerEvent('action', e.currentTarget.dataset.action) }
  }
})
