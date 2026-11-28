import assert from 'node:assert/strict'
import test from 'node:test'
import { torrentProgress, torrentStateLabel } from '../../../plugins.v3/brushflow/src/utils.js'

test('progress controls seeding status independently of transferred bytes', () => {
  const reused = { progress: 1, downloaded: 0, size: 100 }
  const stillDownloading = { progress: 0.999, downloaded: 200, size: 100 }
  assert.equal(torrentProgress(reused), 100)
  assert.equal(torrentStateLabel(reused), '做种中')
  assert.equal(torrentProgress(stillDownloading), 99)
  assert.equal(torrentStateLabel(stillDownloading), '下载中 99%')
  assert.equal(torrentProgress({ progress: null, downloaded: 200, size: 100 }), 0)
  assert.equal(torrentProgress({ downloaded: 100, size: 100 }), 100)
})
