// Preloaded by tests/no_network.test.mjs (node --import): any attempt to reach the network ends the process.
import net from 'node:net'
import tls from 'node:tls'
import dns from 'node:dns'
import http from 'node:http'
import https from 'node:https'
import dgram from 'node:dgram'
const realLookup = dns.lookup
const stop = what => (...args) => { process.stderr.write(`NETWORK ATTEMPT BLOCKED: ${what}\n`); process.exit(97) }
for (const [obj, names, label] of [[net, ['connect', 'createConnection'], 'net'], [tls, ['connect'], 'tls'], [http, ['request', 'get'], 'http'],
  [https, ['request', 'get'], 'https'], [dgram, ['createSocket'], 'dgram'], [dns, ['lookup', 'resolve', 'resolve4', 'resolve6', 'resolveAny'], 'dns'],
  [dns.promises, ['lookup', 'resolve', 'resolve4', 'resolve6', 'resolveAny'], 'dns.promises']]) for (const n of names) obj[n] = stop(`${label}.${n}`)
net.Socket.prototype.connect = stop('net.Socket.connect')
// Node turns a listen address into an IP with dns.lookup; for the literal loopback addresses that asks no server.
dns.lookup = (host, ...rest) => ['127.0.0.1', '::1'].includes(host) ? realLookup(host, ...rest) : stop(`dns.lookup ${host}`)()
globalThis.fetch = stop('fetch')
if (globalThis.WebSocket) globalThis.WebSocket = stop('WebSocket')
// The identity page may listen on this computer's loopback address only; anything else ends the process.
const listen = net.Server.prototype.listen
net.Server.prototype.listen = function (...args) {
  const o = typeof args[0] === 'object' && args[0] !== null ? args[0] : { port: args[0], host: typeof args[1] === 'string' ? args[1] : undefined }
  if (!['127.0.0.1', '::1'].includes(o.host)) return stop(`listen on ${o.host ?? 'all addresses'}`)()
  return listen.apply(this, args)
}
