# Render 部署说明

这个项目是一个 Python Web Service，需要后端接收上传文件，所以不能部署为 Static Site。

## 1. 上传到 GitHub

在 GitHub 新建一个仓库，例如 `protocol-collect`，然后把本项目代码推送上去。

需要提交的关键文件：

- `app.py`
- `public/index.html`
- `public/app.js`
- `public/styles.css`
- `.gitignore`
- `.python-version`
- `render.yaml`

不要提交 `uploads/`，它是运行时上传目录。

## 2. 在 Render 创建服务

推荐方式：使用 Blueprint。

1. 登录 Render。
2. 选择 **New +**。
3. 选择 **Blueprint**。
4. 连接你的 GitHub 仓库。
5. Render 会读取仓库根目录的 `render.yaml`。
6. 确认创建 `protocol-collect` 服务。

部署完成后，Render 会给你一个公网地址，例如：

```text
https://protocol-collect.onrender.com
```

## 3. 持久化上传文件

`render.yaml` 已经配置了 Persistent Disk：

```yaml
disk:
  name: protocol-uploads
  mountPath: /opt/render/project/src/uploads
  sizeGB: 1
```

同时配置：

```yaml
UPLOAD_DIR=/opt/render/project/src/uploads
```

用户上传的文件会保存在这个持久磁盘目录下。没有 Persistent Disk 的情况下，Render 重新部署或重启后上传文件会丢失。

## 4. 费用提醒

因为上传文件需要 Persistent Disk，Render 要求使用付费 Web Service。`render.yaml` 使用的是 `starter` 规格和 `1GB` 磁盘，后续可以在 Render 控制台扩容磁盘，但不能缩小。

## 5. 手动创建方式

如果你不使用 Blueprint，也可以手动创建 Web Service：

- Runtime: `Python 3`
- Build Command: `python --version`
- Start Command: `python app.py`
- Region: `Singapore`
- Instance Type: `Starter`

环境变量：

```text
PYTHON_VERSION=3.12.4
UPLOAD_DIR=/opt/render/project/src/uploads
MAX_FILE_MB=20
MAX_REQUEST_MB=80
RATE_LIMIT_WINDOW_SECONDS=600
RATE_LIMIT_MAX_UPLOADS=5
CAPTCHA_TTL_SECONDS=300
```

Persistent Disk：

```text
Mount Path: /opt/render/project/src/uploads
Size: 1GB
```

## 6. 更新部署

以后修改代码后，推送到 GitHub 默认分支，Render 会自动重新部署。
