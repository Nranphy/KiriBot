import { useEffect, useState } from 'react'
import { request } from '../api'

/** 维护内存会话和实例快照，统一处理管理操作的等待与错误状态。 */
export function useManager() {
  const [token, setToken] = useState('')
  const [instances, setInstances] = useState([])
  const [updated, setUpdated] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [operation, setOperation] = useState(null)
  const [operationLog, setOperationLog] = useState('')

  const call = (path, body) => request(token, path, body)
  async function run(operation) {
    setBusy(true)
    setError('')
    try {
      await operation()
    } catch (cause) {
      setError(cause.message)
    } finally {
      setBusy(false)
    }
  }
  async function synchronize(credential) {
    setInstances(await request(credential, 'instances/list', {}))
    setUpdated(new Date().toLocaleTimeString())
  }
  useEffect(() => {
    if (!token || !operation || !['pending', 'running'].includes(operation.state)) return
    let stopped = false
    let timer
    async function poll() {
      try {
        const body = { operation_id: operation.operation_id }
        const status = await request(token, 'templates/operations/status', body)
        const log = await request(token, 'templates/operations/log', body)
        if (stopped) return
        setOperation(status)
        setOperationLog(log.text)
        if (['pending', 'running'].includes(status.state)) {
          timer = setTimeout(poll, 1000)
        } else {
          await synchronize(token)
        }
      } catch (cause) {
        if (!stopped) {
          setError(cause.message)
          timer = setTimeout(poll, 3000)
        }
      }
    }
    poll()
    return () => { stopped = true; clearTimeout(timer) }
  }, [token, operation?.operation_id, operation?.state])

  function deploy(body) {
    return run(async () => {
      const result = await call('templates/deploy', body)
      setOperationLog('')
      setOperation(result)
    })
  }
  function connect(credential) {
    return run(async () => {
      await request(credential, 'health')
      await synchronize(credential)
      setToken(credential)
    })
  }
  function disconnect() {
    setToken('')
    setOperation(null)
    setOperationLog('')
    setInstances([])
    setUpdated('')
    setError('')
  }
  function operate(id, action) {
    return run(async () => {
      const path = 'instances/' + action + (['start', 'restart'].includes(action) ? '/submit' : '')
      const result = await call(path, { instance_id: id })
      if (['prepare', 'start', 'restart'].includes(action)) {
        setOperationLog('')
        setOperation(result)
      } else {
        setInstances(current => current.map(row => row.instance_id === id ? result : row))
      }
      await synchronize(token)
    })
  }
  return { connected: Boolean(token), instances, updated, busy, error, clearError: () => setError(''),
    operation, operationLog, deploy, connect, disconnect, refresh: () => run(() => synchronize(token)), operate, call, run }
}
