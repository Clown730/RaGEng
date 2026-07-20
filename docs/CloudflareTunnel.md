# Cloudflare Tunnel for Desktop Builds

Phase 3 exposes the local LightRAG backend without router port-forwarding.

## Quick Tunnel

Use this for dev/test and Electron shell work. The URL changes whenever the tunnel restarts.

Install `cloudflared` on Windows:

```powershell
.\scripts\tunnel\install_cloudflared_windows.ps1
```

```powershell
.\scripts\tunnel\start_quick_tunnel.ps1
```

Defaults to `http://localhost:9622` because this repo's local `start_project.ps1` uses port `9622`.
For the stock API port:

```powershell
.\scripts\tunnel\start_quick_tunnel.ps1 -BackendUrl http://localhost:9621
```

The script writes:

- `.cloudflare-tunnel-url`: current `https://*.trycloudflare.com` URL
- `.cloudflare-tunnel.pid`: cloudflared process id
- `logs/cloudflared-quick-tunnel.log`: tunnel log

Verify the tunnel:

```powershell
.\scripts\tunnel\verify_tunnel.ps1
.\scripts\tunnel\verify_tunnel.ps1 -Username admin -Password "your-password"
```

Stop the quick tunnel:

```powershell
.\scripts\tunnel\stop_quick_tunnel.ps1
```

## Named Tunnel

Use this only when the app needs a stable backend URL.

```powershell
cloudflared tunnel login
cloudflared tunnel create lightrag-backend
cloudflared tunnel route dns lightrag-backend api.example.com
```

Create `%USERPROFILE%\.cloudflared\config.yml`:

```yaml
tunnel: lightrag-backend
credentials-file: C:\Users\<you>\.cloudflared\<tunnel-id>.json

ingress:
  - hostname: api.example.com
    service: http://localhost:9622
  - service: http_status:404
```

Install as a Windows service:

```powershell
cloudflared service install
```

For v1, do not put Cloudflare Access service-token secrets inside the Electron app.
Either use the app's JWT auth directly for API routes, or implement the full Access browser login flow later.

## CORS

The API uses bearer/JWT auth rather than cookies. For Electron dev, `CORS_ORIGINS=*` is acceptable.
If tightening later, include the browser dev origin and the Electron origin/custom scheme used by Phase 4.
