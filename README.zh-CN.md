# Nortivation 中文上手指南

**[下载 Mac 或 Windows 安装包](https://github.com/Daniel-Chen-The-Creator/Nortivation/releases/latest)** · [下载源码 ZIP](https://github.com/Daniel-Chen-The-Creator/Nortivation/archive/refs/heads/main.zip)

这是一个单人、本地部署的大学学习网站。界面采用英文，默认多伦多时区。桌面安装包已内置 Python 和运行依赖。课程、手动任务、周历和专注计时器都可以离线用。

## 推荐使用桌面安装包

只需从 [Releases](https://github.com/Daniel-Chen-The-Creator/Nortivation/releases/latest) 下载与你的电脑匹配的一个文件。安装后无需另外安装 Python、VS Code 或 Git。

| 电脑 | 下载与安装 |
| --- | --- |
| Mac，M 系列芯片 | 打开 [Apple Silicon 版](https://github.com/Daniel-Chen-The-Creator/Nortivation/releases/latest/download/Nortivation-macOS-Apple-Silicon.dmg)，把 Nortivation 拖入 Applications。 |
| Mac，Intel 处理器 | 打开 [Intel 版](https://github.com/Daniel-Chen-The-Creator/Nortivation/releases/latest/download/Nortivation-macOS-Intel.dmg)，把 Nortivation 拖入 Applications。 |
| Windows x64 | 运行 [Windows 安装程序](https://github.com/Daniel-Chen-The-Creator/Nortivation/releases/latest/download/Nortivation-Windows-x64-Setup.exe)，安装完成后从开始菜单打开。 |

Mac 在苹果菜单的“关于本机”里查看芯片。当前安装包未经 Apple Developer ID 签名和公证，也没有 Windows 发布者证书，系统可能会提示或阻止启动。请核对发布来源与 SHA256SUMS.txt，也可使用下方的源码方式。

1. 升级前先退出旧程序，使用 Mac 后台自启的用户需要先停用旧服务。桌面版沿用原有本地数据库。若原来在项目里配置过 `.env`，请先核对并将自己的配置放入 `~/.nortivation/.env`，切勿分享。
2. 打开 Nortivation，默认浏览器会自动打开[学习网站](http://127.0.0.1:8765)。点 **Upload PDF** 上传课表，或点 **Add task** 创建任务。账号连接仍需个人单独配置。
3. 关掉浏览器标签页后，保持电脑唤醒并最小化小窗口即可继续提醒。点 **Open planner** 重新打开网页。点 **Quit** 或关闭小窗口会停止同步和提醒。
4. 要卸载时先退出程序。Mac 从应用程序中移除，Windows 在设置的已安装应用中卸载。卸载会保留个人数据。

## 从 v0.10.0 升级

如果使用 v0.10.0，请先退出旧版，备份个人数据目录，按上表手动安装最新版。自 v0.11.0 起，桌面版每次启动和运行期间每 12 小时检查一次 GitHub 正式版。打开 **Settings → Desktop updates** 可手动检查。阅读说明，保存工作并暂停计时，确认安装后才会下载并重启。

Mac 建议使用可写的 Applications 文件夹，Windows 使用默认的个人安装目录。自定义目录、只读位置或源码版需要手动升级。应用内升级会核对 GitHub 文件摘要和 SHA256SUMS.txt，退出旧服务，在个人数据目录的 `backups` 下备份数据库，并用临时数据测试新版启动。安装或启动自检失败时，程序会尝试恢复旧版。断电等意外可能需要手动恢复。备份包含私人数据，请勿分享。

## 查看某一节课

1. 在 **Week** 或 **Agenda** 点一节课，查看时间、原教室、课堂主题、阅读、准备事项、要带的东西，以及从当天起两周内最近的六项未完成作业。停课、换教室、改时间或小测请点 **Original** 核实。无法确定日期或班号时看 **Course updates → Check**。
2. 展开 **Add notes or analyze course material**，可以直接手写和保存笔记。点 **Use class notices** 选用匹配的公告摘录，**Get syllabus** 从已连接的 Canvas 获取可用大纲，**Add PDF** 在本机读取可选中文字的 PDF，文件不超过 6 MB，最多取前 40 页。还可粘贴每周安排。请核对周次、日期和班号。
3. 点 **Preview AI request** 查看日期、周次和文本。删掉个人信息和禁止分享的内容。可以使用已授权的 ChatGPT 套餐，也可以通过自己安装的 Codex CLI 发送，或点 **Copy request** 手动使用。核对引文后点 **Append to notes → Save notes**，只保存这一节的笔记。

## 用源码 ZIP 启动（首次需要联网）

1. 安装 [Python 3.12](https://www.python.org/downloads/)，也支持 3.11 和 3.13。将压缩包解压，把 Nortivation 文件夹放到固定位置。
2. 双击 `Nortivation.command`。如果 Mac 无法直接打开启动文件，在终端输入 `cd `，留一个空格，将 Nortivation 文件夹拖入终端，按回车。再运行 `sh start.sh`。
3. 启动完成后会自动打开网站。如未打开，请访问 [http://127.0.0.1:8765](http://127.0.0.1:8765)。请使用这个完整地址。右上角齿轮可以切换校园时区。
4. 首次打开是空白周历。以后重复第 2 步即可。按 Control+C 停止服务。已有 Git 版本可先停服，在项目文件夹运行 `git pull --ff-only`，然后 `sh start.sh`。升级会保留本机数据。

Windows 用户可安装带 Python Launcher 的 Python，运行 `start.cmd`。Linux 用户可使用与 Mac 相同的启动命令。

## 从旧版升级

先停止旧服务。如果你是在 Mac 上通过 HTTPS 克隆的项目，打开原项目文件夹，在 `main` 分支运行以下命令。

```sh
git remote set-url origin https://github.com/Daniel-Chen-The-Creator/Nortivation.git
git pull --ff-only
sh start.sh
```

目录名可以保留。使用 ZIP 时请在单独的文件夹解压，保留你本机的 `.env` 配置。启动后刷新原来的网页。

新安装默认使用 `~/.nortivation`。如果新目录还没有数据库，程序会直接沿用 `~/.northweek/planner.sqlite3`，保留原有课表、任务、计时和连接配置。两个数据库都存在时优先使用新目录，不合并或移动数据。自定义路径 `NORTIVATION_HOME` 优先于旧的 `NORTHWEEK_HOME`。已有的 Mac 钥匙串条目在更换前继续使用原名称。

如果以前启用了 Mac 登录自启，先运行 `python3 mac_background.py remove` 移除旧启动项。新版手动运行成功后，按 Control+C，再用 `python3 mac_background.py install` 重新启用自启。

## 打开后就能使用

- 点 **Upload PDF**，或把 PDF 拖进首页上传框。核对后点 **Save timetable**。
- 在周历右侧的 **Your courses** 点课程名，就能直接为这门课加作业。也可以输入“机器人项目”“读书”等自定义名称，点 **+** 添加。铅笔可以改自定义名称。**Remove** 只从列表移除，保留课表、任务和计时记录。重新添加同名课程即可恢复。
- 在 **Add an assignment** 填写任务名，确认截止时间、预计小时数和优先级，点 **Add assignment**。作业会出现在周历和本周待办里，点开自建任务可以修改。个人任务可以选 **Personal · no course**，点 **No deadline** 可只放进本周待办。手机上点日历上方的 **Add assignment** 即可跳到表单。
- 只想记件事，在 **Weekly to-do** 输入名字后回车。要安排具体时间，直接点周历的空白格。手机上点日期旁的 **+**。学习时段和截止日期可以分别填写。
- 在 **Study plan** 下方点上栏 **Quercus suggestions** 里的作业卡，任务就会加入下栏 **My tasks**。也可以在下栏直接输入任务名，点 **Add**。手动添加的本周目标和周历任务会直接加入。要提前做下周的作业，可以先选好要学习的那一周，再去 **Tasks** 点作业旁的 **+**。
- 把鼠标移到 **My tasks** 里的卡片上，点击 **×** 可移出当周。键盘用 Tab 可以选到这个按钮，触屏上会一直显示。移出时会取消当周尚未开始的对应自动排程，原任务、截止提醒、手动安排的时间、其他周的选择和计时历史都会保留。正在运行的计时器需要自行暂停或结束。
- **Focus timer** 的下拉箭头列出当周 **My tasks** 里未完成的任务。点放大镜才打开搜索，可按任务名或课程名搜索，回车选择第一项。也可以选 **General study** 自由学习，或点本周待办旁的播放键直接计时。**Pause** 暂停，**Resume** 继续，**Finish** 结束，**History** 可以改时间或删记录。关网页、电脑休眠也计时，离开前请暂停。完成或删除任务会结束这项计时，保留已记录时间。

## 查看和生成周计划

1. 在 **Weekly to-do** 旁点左右箭头翻周，或者在 **Study plan** 的 **Starting** 选择任意日期。待办、四项统计、学习计划和日历会一起跳到该日期所在的周一至周日。
2. 点周数或 **Set term** 可填写学期起止日期、提前设定下学期或跳到已设学期。导入课表时请核对第一天。开学当周是第 1 周，之后每周一加一，阅读周照常计数。替换课表时会保留往期学期日期，重复上课时间只来自当前课表。
3. 在 **My tasks** 选好本周任务，点 **Generate plan**。系统只为当周选中的未完成任务生成学习时段。本地排程无需登录。它先看截止时间，同一截止时间优先安排高优先级任务。已有计时和手动安排的时段会抵扣预计时长。没有填写预计时长且未排时间的任务默认安排 1 小时。
4. **Availability** 可以设置每天最多学几小时及允许的起止时间。默认每天 2 小时，可在早 8 点至晚 10 点之间安排，设为 0 表示休息。每段最多 60 分钟，下一段自动安排的学习至少间隔 15 分钟。系统会避开课程、固定任务和已过去的时段。黄色提示列出排不下的任务和所需时间。
5. 点学习块即可打开任务并开始计时。**Regenerate plan** 只重排所选周接下来的学习块。**Availability → Clear upcoming study blocks** 可以取消本周剩余的自动安排，保留手动时段、任务和计时。过去的周可以回看已保存的计划，未生成过的计划无法补回。右上角箭头可收起计划卡。

**Planned tasks** 合计固定任务和自动学习块。导航栏的 **AI planner** 另行提供未来七天的 ChatGPT 建议。

## 可选登录

右上角 **Sign in** 支持自己的 ChatGPT 或 Google 账号。每台电脑的数据独立。登录用于确认身份，所有人共用同一台电脑上的一份本地数据。退出账号不会锁住日历或清除学习记录，也不会断开另行授权的 Gmail、Canvas 或 Codex。请使用自己的操作系统账户。

- **Continue with ChatGPT** 走[官方开源应用授权流程](https://developers.openai.com/siwc/token-sharing-open-source)。选择 **Sign in only** 只确认身份。要让 AI 帮你学习，还需允许使用自己的 ChatGPT 套餐。退出登录会删除本地的套餐令牌并关闭自动课程分析。如果远程撤销失败，请在 ChatGPT 中检查授权。

- **Google sign-in** 只用来验证邮箱。已配置的电脑可直接点 **Continue with Google**，首次配置见下方「提醒和 Gmail」。仅使用课表、Quercus 或 Mac 自带邮件提醒时，可以跳过 Google 登录。

分享时直接发顶部下载链接。请勿发送已经配置过的文件夹、密钥、个人课表或数据库。

## 导入课表

在 ACORN 的 Timetable & Exams 页面打印每周课表并保存 PDF。一次导入一个学期，使用可选中文字、带英文星期标题的课表，文件不超过 6 MB 和 8 页。扫描图、单独考试安排、其他学校的 PDF 和特别复杂的重叠排版可能识别不全。其他学校可下载 CSV 模板或手动填写。

- 导入后先核对课程、班号、教室和时间。自动填写的学期日期仅为月份范围，请按学院校历填写第一天和最后一天。
- **Week 1** 从第一天所在周的周一算起。隔周实验课必须按课程大纲选 **Weeks 1, 3…** 或 **Weeks 2, 4…**。遇到 Reading Week 和节假日，在 **No classes on** 输入用英文逗号分隔的日期。跳过日期不会改变单双周顺序。
- 点 **Save timetable** 保存。点击某一天的日期查看课程和当天截止任务。点击课程可以修改。**Agenda** 适合小屏浏览。
- 网站只保留一份当前课表。换学期前可以用 **Export .ics** 导出上课安排和有日期的未完成任务。它是一次性快照，重复导入其他日历可能产生重复事件。

## 连接 Quercus

**最容易的路径**是在 Quercus 的 **Calendar → Calendar Feed** 复制私人订阅链接，打开本网站右上角 **Settings → Private calendar feed**，粘贴后点击 **Connect calendar feed**。链接相当于密码，不要发到 GitHub 或贴进聊天。

订阅模式把日历事件的开始时间当作任务时间，全天事件按当天 23:59 处理。可能包含普通活动，不能判断是否提交，也无法覆盖未写截止时间的作业或循环规则事件。请以学校系统为准。

**完整 API 模式**需要学校批准的 Canvas OAuth Developer Key，且学校允许本机回调。将 `.env.example` 复制成 `.env`，填写 `CANVAS_CLIENT_ID` 和 `CANVAS_CLIENT_SECRET`，按英文 README 中的回调地址和两个只读权限配置，重启后点击 **Connect Quercus / Canvas**。其他学校修改 `CANVAS_BASE`。非 Canvas 学校可尝试在 `CALENDAR_FEED` 填入可信的 HTTPS 直连日历地址。API、界面订阅、配置文件订阅按上述顺序优先使用一种。

### 确认同步成功

- 在 **Settings → Quercus / Canvas** 查看上次成功同步时间，点 **Sync now** 手动检查。API 模式下能看到课程数、作业数和未完成数。没有发布作业的在读课程也会出现在 **Your courses**。
- **Quercus suggestions** 按已同步的 Canvas 作业生成。保存课表后，只推荐与该学期和课程相符、在所选周截止的未完成作业。符合条件的无截止日期作业会在最近一次同步所在周推荐。没有课表时，只根据明确的截止日期推荐。单独订阅日历无法提供作业状态。全部任务仍可在 **Tasks** 查看，未选作业的截止提醒也会保留。同一账号重新同步时会保留已选作业所属的周。
- 点作业查看 Canvas 返回的提交状态。缺少数据时显示 **Unknown**。已完成的作业在 **Tasks → Done**。点 **Save estimate & priority** 可给同步作业设定本地预计用时和优先级，再回日历生成学习计划。勾选完成不会替你向学校提交作业。
- 公开版使用学校授权或日历订阅。不要向同学索取个人 Token。作者自测入口默认关闭，仅供开发者本人在本机测试，详见[安全说明](SECURITY.md#quercus-developer-testing)。

## 在日历上看老师的通知

1. 先保存本学期课表，核对开学日期、班号和单双周。连接有相应权限的 Quercus API 后，点 **Settings → Quercus / Canvas → Sync now**，稍等后台检查。仅用 `.ics` 订阅无法获取公告和课程正文。
2. 点 **Weekly calendar → Course updates**，或在 **Week / Agenda** 里点有标记的课。**Change** 表示可能停课或改期，**Topic** 是授课内容，**Prepare** 是课前准备。普通公告按发布日期显示。只有日期、无法对应具体课节的标记会出现在 **Notes** 行。
3. **All** 可查看其他周，**Check** 集中显示需要核实的内容。点 **Open original on Canvas** 核对老师原文和班号。点 **Add to weekly to-do** 可修改标题后加入本地待办。标记不会自动删课、改学习计划或更改导出的日历。变动邮件需单独开启。
4. 用 **Hide note** 隐藏单条标记。在设置的 **Course updates** 下可恢复、查看读取失败的栏目，或单独关闭标记。重新保存课表或修改时区后会清除缓存及隐藏记录，重新匹配。

默认每轮同步检查近 28 天的可见公告，约每 15 分钟检查一次 Modules 及其条目标题和 Pages 正文。权限、限流、休眠及网络会影响刷新。显示 **Saved** 时为旧记录，暂不附到课节。每门课的每类来源最多检查 350 份内容、保留 120 条标记。长文和复杂表格可能只识别一部分。

本地英文规则按课程代码、LEC / TUT / PRA、日期和教学周匹配。公告里的 “this week” 以学校时区的发布日期为准。第一周从开学日所在周的周一算起。明确写了 “No tutorial this week” 或指定周的 Tutorial 栏写了 “None” 才可能提示变动。空白、缺少资料不会被当成停课。附件、图片和校外工具不在读取范围内。**是否去上课请以老师原文为准。**

学校 OAuth 需要先批准[英文说明中的四项额外只读权限](README.md#course-updates-on-your-calendar)，在本机 `.env` 加入 `CANVAS_COURSE_UPDATES=1`，重启并重新授权。原有授权不会自动扩权。作者本人已启用的 Quercus 开发测试连接默认检查这些栏目，受账号实际权限限制。

## 提醒和 Gmail

首次同步会建立现有作业清单，以后发现新增任务或截止日期变化时提醒。距离截止不超过 72 小时且仍未完成的任务会触发一次提醒。首次导入或恢复运行时也会检查。点击铃铛查看记录。浏览器通知在 Settings → Study reminders → Enable alerts 开启，需要页面保持打开。

默认每轮同步完成后等 60 秒再次检查，页面约每 15 秒刷新。学校缓存、网络、休眠和接口故障都会造成延迟，无法保证发布同秒送达。保留 Quercus 自带通知，别关闭重要课程的官方提醒。

**在 Mac 上收邮件最简单的方法**是使用系统自带的「邮件」App。可使用已经添加的 Gmail 地址，无需在 Google Cloud 创建应用。

1. 若还没有邮箱，先在 Mac 的「邮件 → 添加账户」里登录自己的邮箱。
2. 在 Nortivation 点 **Settings → Study reminders → Use Apple Mail**，根据系统提示允许控制「邮件」。选择自己的地址，点 **Enable email reminders**。
3. 点 **Send test email** 后查看收件箱、已发送和发件箱。邮件由本机「邮件」App 处理，发送请求成功不代表已经送达。系统拒绝权限时，可在「系统设置 → 隐私与安全性 → 自动化」检查启动 Nortivation 的程序。切换到后台自启后可能需要重新授权。
4. 可以关掉网页，保持电脑唤醒、本机服务运行。邮箱只接收开启后新产生的提醒。点 **Disconnect** 停止后续邮件，原有课程和任务保留。

**需要 Google 登录或使用 Gmail API 直接发信时**，首次配置一次即可。公开下载包不含客户凭证。

1. 在 [Google Cloud](https://console.cloud.google.com/auth/clients) 选择自己的项目，按页面提示设置受众，测试模式下添加自己的邮箱。要让 Gmail API 发信，还需在同一项目中[启用 Gmail API](https://console.cloud.google.com/apis/library/gmail.googleapis.com)。
2. 选择 **Create client → Desktop app**，命名 Nortivation，下载 JSON 文件并保存在项目文件夹外。桌面客户端免填回调地址。
3. 只登录就点 **Sign in → Google sign-in**。需要邮件提醒就点 **Settings → Study reminders → Set up Gmail**，Mac 上是 **Google setup**。选择或拖入 JSON 文件后，网站会直接跳转到对应的 Google 授权页面。两种用途独立，只有邮件提醒才会请求发信权限。测试授权到期后可重新连接。
4. 以前配置的 Web 客户端及本地 `.env` 仍然可用，回调地址见英文 README。如需更换导入文件，先断开 Gmail，再点 **Settings → Google settings → Forget imported Google file**。撤销 Google 账号授权需在 Google 侧操作。

Mac 用户可选登录后自启。先把项目放在 `~/Projects/Nortivation` 等稳定位置，运行一次 `sh start.sh` 确认成功，然后按 Control+C 停止。运行 `python3 mac_background.py install` 安装当前用户的后台服务。卸载使用 `python3 mac_background.py remove`。移动文件或切回手动启动前先卸载。不要同时运行两个服务。

## 第一次使用 AI planner

打开顶部的 **AI planner**，先看今天可以做哪件事。你可以查看任务、开始计时、试算成绩和安排复习。这些功能在本地运行，免登录。

1. 需要 AI 时，点 **Connect ChatGPT → Continue with ChatGPT**，在 OpenAI 页面确认授权。是否可用取决于账号、工作区和开放范围。直接授权无需另装 Codex 或填写 API Key，会使用你的套餐额度或允许使用的点数。点 **Manage usage** 查看用量。Nortivation 不能读取你的 ChatGPT 历史对话。
2. **Ask about my week** 可询问今天先做什么。默认勾选本周信息，最多包含 20 个任务名、截止日期和忙碌时间。发送前查看预览，可取消勾选。追问时会带上当前标签页的最近三轮对话，点 **Clear chat** 清除。学习偏好可单独勾选。
3. 打开 **Notes & flashcards**、**Practice quiz** 或 **Mistake review**，粘贴文字或选择带文字层的 PDF。核对预览再发送。保存的卡片可以在 **Saved decks** 中复习、标记或删除。
4. **Syllabus** 提取考核项目、占比和日期，并显示引文。逐条核实后再保存。默认截止时间为晚上 11:59，请按原文调整。点 **Review last syllabus** 回到刚才的大纲。**Other timetable** 先展示可编辑的课表，确认后才替换。
5. 七天计划建议单独使用时间段、预算和编号，任务标题留在本地。可复制提示词，也可以使用已授权的套餐。已有 Codex CLI 的用户仍可用自己的登录手动请求。AI 建议不会自动覆盖日历。

## 本地复习和成绩试算

- 在 **Exam plan** 填写课程和考试日期，选择提前 7、14 或 30 天。先预览再添加，跳过已过日期。相同阶段不会重复添加。
- **Edit grades** 填写已评分部分的加权平均分、已评分占比、剩余部分预计分、目标和学分。成绩按学期保存在本地。GPA 按[多大本科示例分档](https://engineering.calendar.utoronto.ca/sites/default/files/PDFs/Engineering-2026-2027.pdf#page=139)加权估算。实际结果请核对院系规则、期末最低分及取整要求。

## 可选的 Autopilot

所有开关默认关闭。保持电脑唤醒并运行 Nortivation。

- **Review Quercus updates with ChatGPT** 需要已授权的套餐、课程更新权限和匹配的课表。启用后会发送未来 14 天匹配课程的短摘录和日期，以及近期公告。首次检查会包含已有的匹配内容。每个校园日默认最多 3 次，可调为 1 到 8 次，每次最多 8 条。手动请求另计。请先确认学校允许分享这些资料。自动清理可能遗漏个人信息。核对原文后再决定是否添加任务或调整出勤。AI 不会替你交作业或取消上课。
- **Use estimated effort** 根据专注历史和任务类型补充缺失的工时。**Adjust study blocks automatically** 只调整已生成的本周未来学习块，保留手动安排和已过去的学习块，计时过程中暂缓调整。
- 早报在 07:00 至 13:00、晚报在 19:00 至午夜、周报在周日 17:00 至午夜各生成一次，按校园时区计算。默认只在通知中心查看，需要邮件时再勾选发送并连接邮箱。报告不消耗 AI 额度。

## 开源前

上传解压后的项目源码即可。原始课表、私人日历链接、`.env`、虚拟环境、导出文件和 `~/.nortivation` 中的数据库都不能上传。账户令牌与数据保存在本机 SQLite，未单独加密。仅限可信的个人电脑。更详细的接入限制、排错与数据清除方法见 [README](README.md) 和 [安全说明](SECURITY.md)。
