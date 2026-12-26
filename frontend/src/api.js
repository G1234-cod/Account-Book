export class ApiError extends Error {
  constructor(status, code, message) {
    super(message || '请求失败')
    this.status = status
    this.code = code
  }
}

export async function api(path, opts = {}) {
  const { method = 'GET', body, form } = opts
  const headers = { ...(opts.headers || {}) }
  const init = { method, credentials: 'same-origin', headers }
  if (form) {
    init.body = form
  } else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    init.body = JSON.stringify(body)
  }
  let resp
  try {
    resp = await fetch('/api/v1' + path, init)
  } catch (e) {
    throw new ApiError(0, 'NETWORK', '无法连接服务端，请检查网络后重试')
  }
  const ct = resp.headers.get('content-type') || ''
  let data = null
  if (ct.includes('application/json')) {
    data = await resp.json().catch(() => null)
  } else {
    data = await resp.text().catch(() => '')
  }
  if (!resp.ok) {
    const message = (data && data.message) || `请求失败（${resp.status}）`
    throw new ApiError(resp.status, (data && data.code) || 'ERROR', message)
  }
  return data
}

export async function apiBlob(path) {
  let resp
  try {
    resp = await fetch('/api/v1' + path, { credentials: 'same-origin' })
  } catch (e) {
    throw new ApiError(0, 'NETWORK', '无法连接服务端')
  }
  if (!resp.ok) {
    let data = null
    try {
      data = await resp.json()
    } catch (e) {
      /* ignore */
    }
    throw new ApiError(resp.status, (data && data.code) || 'ERROR', (data && data.message) || `请求失败（${resp.status}）`)
  }
  return resp.blob()
}
