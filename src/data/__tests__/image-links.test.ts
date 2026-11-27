import { describe, expect, it } from 'vitest'
import { zSpeciesImage } from '../pack-manifest'

const image = { id: 'i', aspect: 'profile', credit: 'c', license: 'CC BY-SA 4.0', thumbUrl: 'img/x.jpg' }

describe('image attribution links are http(s) only', () => {
  it('accepts source and licence links', () => {
    expect(zSpeciesImage.safeParse({ ...image, sourceUrl: 'https://commons.wikimedia.org/wiki/File:X.jpg', licenseUrl: 'https://creativecommons.org/licenses/by-sa/4.0/' }).success).toBe(true)
  })
  it('rejects script/data URLs', () => {
    expect(zSpeciesImage.safeParse({ ...image, sourceUrl: 'javascript:alert(1)' }).success).toBe(false)
    expect(zSpeciesImage.safeParse({ ...image, licenseUrl: 'data:text/html,x' }).success).toBe(false)
  })
})
