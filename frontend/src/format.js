const dollars = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })
const plain = new Intl.NumberFormat('en-US', { maximumFractionDigits: 6 })

export const money = n => dollars.format(n)
export const count = n => plain.format(n)
