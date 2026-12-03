/**
 * Cloudflare Worker: 将 http://3.25.211.44:8080/report.html 挂到 Cloudflare 节点后面。
 *
 * 部署方式：
 * 1. 登录 Cloudflare Dashboard (已登录)：https://dash.cloudflare.com
 * 2. 进入 Workers & Pages → 创建服务（例如命名为 "report-proxy"）
 * 3. 将本文件内容粘贴为 Worker 脚本并部署
 * 4. 分配一个路由（workers.dev 子域或自定义域名），即可通过 CF 节点访问
 */
export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);

    // 仅代理 /report.html（及其静态资源），其余 404
    if (!url.pathname.startsWith("/report.html")) {
      return new Response("Not Found", { status: 404 });
    }

    const target = "http://3.25.211.44:8080" + url.pathname + url.search;

    try {
      const resp = await fetch(target, {
        method: request.method,
        headers: request.headers,
        body: request.body,
        redirect: "manual",
      });

      // 拷贝响应头（剔除 hop-by-hop 头）
      const headers = new Headers(resp.headers);
      const hopByHop = [
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
      ];
      for (const h of hopByHop) {
        headers.delete(h);
      }

      // 允许跨域，便于前端/脚本直接调用
      headers.set("Access-Control-Allow-Origin", "*");
      headers.set("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS");
      headers.set("Access-Control-Allow-Headers", "content-type");
      headers.set("CF-Proxy-By", "workers");

      return new Response(resp.body, {
        status: resp.status,
        statusText: resp.statusText,
        headers,
      });
    } catch (err) {
      return new Response("Upstream error: " + String(err), { status: 502 });
    }
  },
};
