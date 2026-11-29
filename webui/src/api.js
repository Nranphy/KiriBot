/** 使用当前会话的管理令牌调用同源 Manager 接口。 */
export async function request(token, path, body) {
  const response = await fetch('/api/' + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(30000),
    redirect: 'error',
  })
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    throw new Error(typeof error.detail === 'string' ? error.detail : '管理接口请求失败（HTTP ' + response.status + '）')
  }
  if (response.status !== 204) return response.json()
}
