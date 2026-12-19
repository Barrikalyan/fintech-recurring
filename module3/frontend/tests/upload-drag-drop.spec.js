import { test, expect } from '@playwright/test'

async function makeDataTransfer(page, name, mimeType, bytes) {
  return page.evaluateHandle(({ name, mimeType, bytes }) => {
    const file = new File([new Uint8Array(bytes)], name, { type: mimeType })
    const transfer = new DataTransfer()
    transfer.items.add(file)
    return transfer
  }, { name, mimeType, bytes: Array.from(bytes) })
}

test('drag-and-drop CSV selection, validation, upload and reupload', async ({ page }) => {
  await page.goto('http://127.0.0.1:5173/')
  const dropzone = page.locator('.dropzone')
  await expect(dropzone).toBeVisible()

  const validCsv = new TextEncoder().encode(
    'transaction_id,merchant,amount,date\n' +
    'T001,Netflix,199,2026-01-01\n' +
    'T002,Spotify,119,2026-01-02\n'
  )
  const validTransfer = await makeDataTransfer(page, 'dragged.csv', 'text/csv', validCsv)

  await dropzone.dispatchEvent('dragenter', { dataTransfer: validTransfer })
  await expect(dropzone).toHaveClass(/dragging/)

  await dropzone.dispatchEvent('dragleave', { dataTransfer: validTransfer })
  await expect(dropzone).not.toHaveClass(/dragging/)

  await dropzone.dispatchEvent('dragenter', { dataTransfer: validTransfer })
  await expect(dropzone).toHaveClass(/dragging/)
  await dropzone.dispatchEvent('drop', { dataTransfer: validTransfer })
  await expect(dropzone).not.toHaveClass(/dragging/)
  await expect(dropzone).toContainText('dragged.csv')
  await expect(dropzone).toContainText(/B|KB/)

  const uploadResponse = page.waitForResponse(
    response => response.url().includes('/api/transactions/upload') && response.request().method() === 'POST'
  )
  await page.locator('.upload-submit').click()
  const response = await uploadResponse
  expect([201, 200]).toContain(response.status())

  await expect(page.locator('.notice.success')).toBeVisible()
  await page.reload()
  await expect(page.locator('.stat-card').first()).toBeVisible()

  const reuploadTransfer = await makeDataTransfer(page, 'dragged.csv', 'text/csv', validCsv)
  await dropzone.dispatchEvent('drop', { dataTransfer: reuploadTransfer })
  await expect(dropzone).toContainText('dragged.csv')
  const reuploadResponse = page.waitForResponse(
    response => response.url().includes('/api/transactions/upload') && response.request().method() === 'POST'
  )
  await page.locator('.upload-submit').click()
  await reuploadResponse
  await expect(page.locator('.notice.success')).toBeVisible()

  const invalidTransfer = await makeDataTransfer(page, 'payments.pdf', 'application/pdf', new TextEncoder().encode('PDF'))
  await dropzone.dispatchEvent('drop', { dataTransfer: invalidTransfer })
  await expect(page.locator('.notice.error')).toContainText('Only CSV')

  const emptyTransfer = await makeDataTransfer(page, 'empty.csv', 'text/csv', new Uint8Array())
  await dropzone.dispatchEvent('drop', { dataTransfer: emptyTransfer })
  await expect(page.locator('.notice.error')).toContainText('empty')

  const oversizedTransfer = await page.evaluateHandle(() => {
    const file = new File([new Uint8Array(10 * 1024 * 1024 + 1)], 'large.csv', { type: 'text/csv' })
    const transfer = new DataTransfer()
    transfer.items.add(file)
    return transfer
  })
  await dropzone.dispatchEvent('drop', { dataTransfer: oversizedTransfer })
  await expect(page.locator('.notice.error')).toContainText('10 MB')

  await page.locator('input[type=file]').setInputFiles({
    name: 'chooser.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(validCsv),
  })
  await expect(dropzone).toContainText('chooser.csv')
  await expect(page.locator('.upload-submit')).toBeEnabled()
})
