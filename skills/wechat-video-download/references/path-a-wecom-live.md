# 路径 A：企业微信直播回放取直链与下载

适用于拿到 `#小程序://企业微信直播/...` 一类分享口令，且目标直播已在本机微信播放过的情况。无需抓包、装证书或改代理。

## 执行步骤

### 1. 定位小程序播放日志
- 日志路径：`app_data/radium/users/<用户目录>/applet/local/<小程序appid>/usr/liveplay.log`
- macOS 容器前缀：`~/Library/Containers/com.tencent.xinWeChat/Data/Documents/app_data/`
- 同目录附近还有 `miniprogramLog/log*`。
- 不要去翻 `Caches/liteav` 或微信/企业微信客户端视频缓存——直播流式播放不落地，缓存为空。

### 2. 提取明文直链
- 优先从日志中最新一条 `new_get_liveinfo` 的 response 提取：
  1. **遍历全部 `cloud_info.files[]` 条目取非空的 `trans_video_url`**（转码后的单一 mp4 文件，**首选**；注意 `files[0].trans_video_url` 常为空字符串，真正地址常在 `files[1]` 等后续条目中）
  2. `video_url`（原画 m3u8，若所有条目均无 `trans_video_url` 再选，需合并分片）
- 兜底检索命令：
  ```bash
  grep -rhoiE 'https?://[^"[:space:],}]+' "<日志目录>"/log* | sort -u
  ```
- 直链域名通常形如 `*.vod2.myqcloud.com`，一般不带鉴权参数，但仍具时效性，拿到后尽快下载。

### 3. 验证并下载 mp4
1. 先验证连通性与文件大小（确认返回 HTTP 200 且 `Content-Length > 0`；若本地已有同名旧件，可比对响应头 `Etag` 与本地 MD5，一致则免重复下载）：
   ```bash
   curl -sS -L -I --max-time 20 "<直链>"
   ```
2. 支持断点续传下载：
   ```bash
   curl -L -C - --retry 3 -o "<标题>.mp4" "<直链>"
   ```
3. 用 `ffprobe` 核对本地 mp4 的时长、编码与分辨率，与日志信息对齐，确认未截断：
   ```bash
   ffprobe -v error -show_entries format=duration:stream=codec_type,codec_name,width,height -of default=noprint_wrappers=1 "<标题>.mp4"
   ```

若下载的是 m3u8，使用 `ffmpeg -i "<直链>" -c copy "<标题>.mp4"` 合并后同样用 `ffprobe` 核对。验证通过后回到 `SKILL.md` 的「公共环节 1」。

## 排查顺序（从上往下）

| 现象 | 原因 | 处理 |
|---|---|---|
| 找不到 `liveplay.log` 或小程序目录 | 本机微信从未打开过该直播 | 请用户在本机微信打开并播放目标直播；若只在手机看过，改用手机录屏或手机抓包拿直链后再走第 3 步 |
| 日志存在，但 grep 不到任何 http 链接 | 直播流式播放不落地 mp4，或日志字段结构不同 | 正常现象，别去翻 `Caches/liteav`；直接查找 `new_get_liveinfo` 响应体里的 `cloud_info` 字段 |
| 只有 `video_url`（m3u8），没有 `trans_video_url` | 仅返回原画流 | 优先确认是否存在 `cloud_info.files[].trans_video_url`；确实没有则拉取 m3u8 并用 `ffmpeg` 合并 |
| `curl -I` 返回 403 或 `Content-Length` 为 0 | 直链过期或需刷新鉴权 | 在本机微信重新播放直播刷新日志，取最新直链，重新 `curl -I` 验证返回 200 后再下 |
| 下载文件时长/分辨率与日志不符 | 中途断流或分片不完整 | 用 `curl -L -C -` 续传，或重新取链重下，直至 `ffprobe` 核对一致 |
