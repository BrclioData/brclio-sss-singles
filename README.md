# Brclio 精选儿歌单曲

本项目是站内播放器。431 首精选单曲通过稳定的 `work_id` 配对原音频和带声音的原视频。412 首的 824 个原件占 9,901,899,322 字节，19 首的 38 个原件占 2,902,159,104 字节，留待其他平台部署。曲目按成对字节数从小到大纳入同一团队的免费预算。

| 内容 | 地址 |
| --- | --- |
| 站内播放 | [精选单曲](https://59.media.bornforthis.cn/) |
| 音频和视频配对 | [单曲总表](https://59.media.bornforthis.cn/singles/tracks.json) |
| 原音频 | [音频 JSON](https://59.media.bornforthis.cn/singles-audio.json) |
| 带声原视频 | [视频 JSON](https://59.media.bornforthis.cn/singles-video.json) |
| 迁移交接 | [发布文件、原件来源与提示词](https://github.com/BrclioData/brclio-sss-singles/releases/tag/singles-originals-v1) |

音频和视频 JSON 的 `items` 保存本站提供的音视频，`pending` 分别列出其余 19 首，待部署的 `playback_url` 为空。曲目详情页使用 `/?song=作品ID&play=audio` 或 `play=video`。站内播放器保留原文件的容器、编码、清晰度与音轨。

## 生产构建

Vercel 团队 `brclioai-5086` 的生产源是本公开仓库的 `main`。Vercel 运行 `python3 build.py`，将 `site/` 和通过校验的原件发布到 `dist/`。构建锁 `media-lock.json` 固定公开仓库、提交、路径、字节数、SHA-256 和 Git blob。站点成品、目录和 824 份媒体合计须小于 10,000,000,000 字节。再次部署前请检查目标团队已用存储。

## 域名与旧地址

59 号域名用于目录。1–5、13–16 号域名承载所选曲目的原件。原件使用 `/originals/{work_id}/audio.{ext}` 和 `/originals/{work_id}/video.mp4`。这批域名原先的 `/a/`、`/v/` 和目录 `/sNNN/` 播放地址会重定向到原 Cloudflare Pages 版本。老版四份 JSON 及目录之间的配对可继续使用。其他分仓的 DNS 由各自的部署方管理。
