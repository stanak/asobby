// asobby web i18n (ja / en). 文言はすべてここに集約する。
// 言語は localStorage に永続化し、切替時はリロードで反映する。

(function () {
  "use strict";

  const STORAGE_KEY = "asobby-lang";
  const LANGS = ["ja", "en"];

  const LANG_SWITCH_LABEL = {
    ja: "English",
    en: "Japanese",
  };

  function isLang(v) {
    return v === "ja" || v === "en";
  }

  function detectLang() {
    const q = new URLSearchParams(location.search).get("lang");
    if (isLang(q)) return q;
    const saved = localStorage.getItem(STORAGE_KEY);
    if (isLang(saved)) return saved;
    const nav = navigator.language.toLowerCase();
    if (nav.startsWith("ja")) return "ja";
    return "en";
  }

  let lang = detectLang();

  const ja = {
    // nav
    "nav.lobby": "ロビー",
    "nav.stats": "戦績",
    "nav.replays": "リプレイ検索",
    "nav.frameData": "フレームデータ",
    "nav.clientDownload": "クライアント DL",
    "nav.guide": "使い方",
    "nav.settings": "設定",
    "nav.support": "ご支援",
    "nav.feedback": "意見・報告",
    "nav.privacy": "プライバシーポリシー",
    "common.privacyHint": "取得する情報・公開範囲・保存方針・利用終了について",

    "clientUpdate.banner": "Windows クライアント v{version} が公開されています",
    "clientUpdate.download": "GitHub で見る",
    "clientUpdate.dismiss": "閉じる",

    // common
    "common.appName": "asobby",
    "common.loading": "読み込み中...",
    "common.loadFailed": "読み込みに失敗しました",
    "common.networkError": "通信に失敗しました",
    "common.errorWithStatus": "エラー ({status})",
    "common.errorWithStatusDetail": "エラー ({status}): {detail}",
    "common.copied": "コピーしました",
    "common.clickToCopy": "クリックでコピー",
    "common.noData": "データなし",
    "common.more": "もっと見る",
    "common.upload": "アップロード",
    "common.clearAll": "すべてクリア",
    "common.removeFilter": "解除",
    "common.vs": " vs ",
    "common.vsLower": "vs ",
    "common.unknown": "(不明)",
    "common.hostWaiting": "募集中",
    "common.hostConnected": "接続中",
    "common.hostUnknown": "状態不明",
    "lobby.rankStatus.unset": "未設定",
    "lobby.rankStatus.initial": "初期設定",
    "lobby.rankStatus.provisional": "暫定・{n}戦",
    "lobby.rankStatus.ranked": "ランク戦{n}戦",
    "lobby.rankStatus.unknown": "実績不明",
    "lobby.rankStatusTitle.unset": "開始ランク未選択・ランク戦0戦。ランク戦による評価はまだありません。",
    "lobby.rankStatusTitle.initial": "開始ランク設定済み・ランク戦0戦。対戦結果による評価はまだありません。",
    "lobby.rankStatusTitle.provisional": "累計ランク戦{n}戦。初回の昇降格判定に必要な50戦未満です。",
    "lobby.rankStatusTitle.ranked": "累計ランク戦{n}戦。50戦以上の記録があります。実力や現在ランクの妥当性を保証する表示ではありません。",
    "lobby.rankStatusTitle.unknown": "アカウントのランク戦実績を確認できません。未設定・0戦とは区別しています。",
    "common.none": "(なし)",
    "common.unspecified": "(指定なし)",
    "common.countItems": "{n} 件",
    "common.totalGames": "全 {n} 戦",
    "common.failed": "失敗",
    "common.dl": "DL",
    "common.stream": "▶ 配信",
    "common.connecting": "接続中...",
    "common.reconnecting": "再接続中...",
    "common.realtimeUpdating": "リアルタイム更新中",
    "common.onlineCount": "オンライン {n}人",
    "common.onlineCountTitle": "現在 asobby.com を閲覧中の人数",
    "common.discordLoginRequired": "Discord ログインが必要です",
    "common.loginGateClientHint":
      "asobby クライアント（トレイメニュー「Discord でログイン」）からログインしてください。",
    "common.resultWin": "○",
    "common.resultLoss": "×",
    "common.badgeGiu": "Giu",
    "common.badgeAp": "AP",
    "common.badgeUncertainTitle":
      "NATタイプの問題で凸れない可能性があります",
    "common.badgeUnreachable": "⚠ 凸れない?",
    "common.unreachableTitle":
      "募集中の到達確認に連続で失敗しています。現在このホストには凸れない可能性があります（ポート開放や AutoPunch が切れた等）",
    "common.sortAsc": " ▲",
    "common.sortDesc": " ▼",

    "auth.loginOk": "ログイン完了",
    "auth.loginFail": "ログイン失敗",
    "auth.closeTab": "このタブは閉じて構いません。",
    "auth.cancelled": "ログインがキャンセルされました。",
    "auth.discordFailed": "Discord との連携に失敗しました。",
    "auth.discordUserFailed": "Discord ユーザー情報の取得に失敗しました。",
    "auth.discordUserInvalid": "Discord ユーザー情報が不正です。",
    "auth.loginSuccess": "{name} としてログインしました。アプリに戻ってください。",

    // lobby
    "lobby.pageTitle": "asobby - 非想天則ロビー",
    "lobby.subtitle": "非想天則 対戦募集ロビー",
    "lobby.rankChoiceTitle":
      "ランクマの開始ランクを選択できます（初回のみ・未選択なら N）",
    "lobby.loginGateLine1": "募集一覧を見るには Discord ログインが必要です。",
    "lobby.loginGateGuide": "はじめての方 — 使い方を見る",
    "lobby.sectionRanked": "ランクマ募集",
    "lobby.sectionCasual": "カジュアル募集",
    "lobby.colMatch": "Match",
    "lobby.colUser": "User",
    "lobby.colRank": "Rank",
    "lobby.colCap": "Require",
    "lobby.colRequire": "Require",
    "lobby.colStream": "Stream",
    "lobby.colComment": "Comment",
    "lobby.colPing": "Ping",
    "lobby.colAddr": "Addr",
    "lobby.emptyRanked": "現在ランクマ募集はありません",
    "lobby.emptyCasual": "現在カジュアル募集はありません",
    "lobby.loggedInAs": "{name} でログイン中 ({rank})",
    "lobby.rankConfirm":
      "開始ランクを {label} にします。この選択は一度だけです。よろしいですか？",
    "players.rankChangeTitle": "ランクを変更する（1回のみ）",
    "players.rankChangeHelp": "初回選択とは別に、E・N・Ex・H・Lへ一度だけ変更できます。現在Phの方は対象外です。戦績は残り、昇降格の判定は変更後の対戦から始め直します。",
    "players.rankChangeConfirm": "ランクを {current} から {label} に変更します。一度しか使えず、取り消せません。戦績は残り、昇降格の判定は変更後から始め直します。よろしいですか？",
    "players.rankChangeImmediate": "プロフィールの保存とは別に、確認後すぐに適用されます。編集中のプロフィールは保存・破棄されません。",
    "players.rankChanged": "ランクを {rank} に変更しました。プロフィールを編集している場合は、別途「保存」してください。",
    "lobby.rankDescEasy": "初心者にお勧め",
    "lobby.rankDescNormal": "通常のスタート地点・初級者以上",
    "lobby.rankDescEx": "中級者層",
    "lobby.rankDescHard": "中級者以上",
    "lobby.rankDescLuna": "上級者以上",

    "lobby.chatTitle": "ロビーチャット(感想戦などにもどうぞ)",
    "lobby.chatPlaceholder": "メッセージを入力 (@でメンション)",
    "lobby.chatSend": "送信",
    "lobby.chatHide": "ロビーチャットを隠す",
    "lobby.chatShow": "ロビーチャットを表示",
    "lobby.chatEmpty": "まだメッセージはありません",
    "lobby.chatExternal": "外部連携",
    "lobby.chatCooldown": "しばらく待ってから送ってください",
    "lobby.pingUnavailable": "—",
    "lobby.pingClientRequired":
      "閲覧者 PC で asobby クライアントを起動し、ブラウザで localhost への接続を許可すると Ping を表示できます",
    "lobby.pingBannerTitle": "Ping 列を表示するには追加の設定が必要です",
    "lobby.pingBannerBody":
      "ロビーは閲覧者 PC の asobby クライアント (127.0.0.1) と通信して Ping を測定します。初回はブラウザが「ローカル ネットワークへのアクセス」の許可を求めます。",
    "lobby.pingBannerDenied":
      "ブラウザでローカル接続がブロックされています。アドレスバー左のサイト設定 → 「ローカル ネットワークへのアクセス」（または「ループバック ネットワークへのアクセス」）を「許可」にしてから再試行してください。",
    "lobby.pingBannerChecklist":
      "確認: (1) asobby クライアントが起動している (2) ブラウザで localhost への接続を許可している",
    "lobby.pingBannerRetry": "接続を再試行",
    "lobby.pingBannerRetrying": "確認中…",
    "lobby.pingBannerGuide": "詳しい手順（使い方）",
    "lobby.pingProbeFailed":
      "あなたの PC からホストへ UDP で到達できません (Autopunch / ポート開放 / 天則ホスト待機を確認)",
    "lobby.pingThresholdHint": "警告しきい値: {threshold}ms",

    // stats
    "stats.pageTitle": "asobby - 戦績",
    "settings.pageTitle": "asobby - 設定",
    "settings.title": "asobby 設定",
    "settings.subtitle": "通知と表示",
    "settings.gateLine1": "設定を変更するには Discord ログインが必要です",
    "settings.faviconSection": "タブ favicon 通知",
    "settings.faviconHint":
      "ロビーに条件を満たす他人の募集があるとき、ブラウザタブのアイコンに色付きの点が表示されます。Ping 条件はデスクトップクライアント起動時のみ有効です。",
    "settings.legendRanked": "青 — ランクマ",
    "settings.legendCasual": "緑 — カジュアル",
    "settings.rankedEnabled": "ランクマ募集を通知する",
    "settings.rankedSameBand": "自分と同じランク帯のランクマのみ",
    "settings.casualEnabled": "カジュアル募集を通知する",
    "settings.excludeInBattle": "対戦中の募集は除外する",
    "settings.maxPingMs": "Ping 上限 (ms)",
    "settings.requirePing": "Ping が測れない募集は通知しない",
    "settings.save": "保存",
    "settings.saving": "保存中…",
    "settings.saved": "保存しました",
    "settings.saveFailed": "保存に失敗しました",
    "feedback.pageTitle": "asobby - 意見・報告",
    "feedback.subtitle": "ご意見・不具合報告",
    "feedback.title": "意見・報告フォーム",
    "feedback.lead": "不具合・要望・その他のご意見をお送りください。管理者が内容を確認します。",
    "feedback.loginRequired": "意見・報告を送るには Discord ログインが必要です",
    "feedback.categoryLabel": "カテゴリ",
    "feedback.categoryBug": "不具合",
    "feedback.categoryFeature": "要望",
    "feedback.categoryOther": "その他",
    "feedback.textLabel": "内容",
    "feedback.textPlaceholder": "内容を入力...",
    "feedback.submit": "送信",
    "feedback.sent": "送信しました。ありがとうございます。",
    "feedback.cooldown": "送信間隔の制限中です。あと {sec} 秒お待ちください",
    "feedback.bugNote": "不具合報告の場合は、できるだけ最新版の Windows クライアントをご利用のうえ、再現手順や症状を具体的に書いてください。",
    "stats.title": "asobby 戦績",
    "stats.subtitle": "非想天則 対戦記録",
    "stats.loadingMatches": "対戦データを読み込み中...",
    "stats.gateLine1": "戦績を見るには Discord ログインが必要です",
    "stats.resync": "サーバーと再同期",
    "stats.resyncing": "再同期中...",
    "stats.resyncDone": "再同期しました（全 {n} 件, {time}）",
    "stats.resyncFailed": "再同期に失敗しました",
    "stats.ranked": "ランクマ",
    "stats.filter": "絞り込み",
    "stats.facetMyChar": "自キャラ別",
    "stats.facetOppChar": "相手キャラ別",
    "stats.facetOppProfile": "相手プロファイル別",
    "stats.colChar": "キャラ",
    "stats.colProfile": "プロファイル",
    "stats.colGames": "対戦",
    "stats.colWins": "勝",
    "stats.colLosses": "負",
    "stats.colWinRate": "勝率",
    "stats.colRating": "レート",
    "stats.history": "対戦履歴",
    "stats.unconfirmed": "未確定の対戦報告",
    "stats.private": "本人のみ",
    "stats.reportCount": "{count}件",
    "stats.reportsUnavailable": "未確定の報告を取得できないため、確定分のみ表示しています。",
    "stats.unconfirmedHint": "勝敗が記録された報告は個人戦績に含めています。ランクマや公開統計には確定した試合だけを使います。日時は日本時間です。",
    "stats.reportedTime": "対戦終了（端末の申告）",
    "stats.receivedTime": "受信 {time}",
    "stats.reportStatus": "状態と理由",
    "stats.reportScore": "ホスト – ゲスト",
    "stats.draw": "引き分け",
    "stats.retry": "再読み込み",
    "stats.pending": "保留",
    "stats.conflict": "不一致",
    "stats.reason.missing_battle_start": "対戦開始の記録がなく、結果の再送だけでは確定できません。",
    "stats.reason.missing_peer_start": "対戦相手の開始報告を確認できませんでした。",
    "stats.reason.waiting_for_peer": "対戦相手からの結果報告を待っています。",
    "stats.reason.changed_result": "再送された結果が最初の報告と異なります。",
    "stats.reason.players_changed": "開始時と終了時のプロファイルが異なります。",
    "stats.reason.result_disagreement": "同じ試合の報告内容に食い違いがあります。",
    "stats.reason.missing_battle_duration": "対戦時間が報告されていません。",
    "stats.reason.invalid_battle_duration": "対戦時間とサーバーの記録が合いません。",
    "stats.reason.legacy_clock_skew_or_delay": "端末の対戦時刻と受信時刻に大きな差があります。",
    "stats.reason.legacy_missing_shared_id": "旧形式の報告に共通の試合IDがありません。",
    "stats.reason.legacy_ambiguous_match": "旧形式の報告で試合を特定できませんでした。",
    "stats.reason.unknown": "試合の記録を確認できませんでした。",
    "stats.colDateTime": "日時",
    "stats.colMyChar": "自キャラ",
    "stats.colOppChar": "相手キャラ",
    "stats.colOppProfile": "相手プロファイル",
    "stats.colResult": "勝敗",
    "stats.colScore": "スコア",
    "stats.colRanked": "ランクマ",
    "stats.colReplay": "リプレイ",
    "stats.importTitle": "天則観インポート",
    "stats.importDesc":
      "天則観 (tsk) の戦績DB (.db) をアップロードすると過去の対戦が取り込まれます。同じファイルを再アップロードしても重複しません。",
    "stats.selectFile": "ファイルを選択してください",
    "stats.importResult":
      "取り込み: {imported} 件 / 重複スキップ: {skippedDup} 件 / 不正スキップ: {skippedInvalid} 件（全 {total} 行）",
    "stats.uploadFailed": "アップロードに失敗しました",
    "stats.filterMyChar": "自キャラ: {name}",
    "stats.filterOppChar": "相手: {name}",
    "stats.filterOppProfile": "相手プロファイル: {profile}",
    "stats.filterDateRange": "日付: {dateFrom} 〜 {dateTo}",
    "stats.dateFrom": "日付 (from)",
    "stats.dateTo": "日付 (to)",
    "stats.datePresetToday": "今日",
    "stats.datePresetYesterday": "昨日",
    "stats.datePresetThisMonth": "今月",
    "stats.datePresetThisYear": "今年",
    "stats.filterHint":
      "下の表でキャラ名やプロフ名の行をクリックすると、自キャラ・相手キャラ・相手プロファイル別に絞り込めます。複数条件の同時絞り込みも可能です。",
    "stats.rankedOnly": "ランクマのみ",
    "stats.summaryMain":
      "{games} 戦 {wins} 勝 {losses} 敗 勝率 {rate}",
    "stats.summaryRecent": "直近{n}: ",
    "stats.summaryRecentPartial": " ({games}戦)",
    "stats.currentRank": "現在ランク: {rank}",
    "stats.rankedTotalLabel": "ランクマ総合成績:",
    "stats.rankedTotalRecord": "{wins}-{losses}",
    "stats.winRateLabel": "勝率:",
    "stats.rankedTotalGames": "（{games} 戦）",
    "stats.rankedRecent50": "直近 50 戦: {rate}（{wins}勝 / {games}戦）",

    // replays
    "replays.pageTitle": "asobby - リプレイ検索",
    "replays.title": "asobby リプレイ検索",
    "replays.subtitle": "非想天則 リプレイ一覧",
    "replays.searchCriteria": "検索条件",
    "replays.playerName": "プレイヤー名",
    "replays.playerPlaceholder": "プロファイル名 / Discord 名",
    "replays.char1": "キャラ 1",
    "replays.char2": "キャラ 2 (対面)",
    "replays.dateFrom": "日付 (from)",
    "replays.dateTo": "日付 (to)",
    "replays.sortOrder": "並び順",
    "replays.sortDateDesc": "新しい順",
    "replays.sortDateAsc": "古い順",
    "replays.sortRankDesc": "ランク高い順",
    "replays.search": "検索",
    "replays.results": "検索結果",
    "replays.promptSearch": "条件を入力して検索してください",
    "replays.searching": "検索中...",
    "replays.searchFailed": "検索に失敗しました",
    "replays.noResults": "該当するリプレイがありません",
    "replays.resultMeta": "{shown} / {total} 件表示",
    "replays.colDateTime": "日時",
    "replays.colHost": "ホスト",
    "replays.colClient": "クライアント",
    "replays.colResult": "勝敗",
    "replays.colRanked": "ランクマ",
    "replays.colDL": "DL",
    "replays.badgeDiscord": "Discord",
    "replays.badgeProfile": "プロファイル",

    // msg (lobby messages / toasts)
    "msg.send": "✉ 送る",
    "msg.sent": "✉ 送信済",
    "msg.waiting": "✉ 待機中",
    "msg.sentOk": "送信しました",
    "msg.cooldown": "しばらく待ってから送ってください",
    "msg.askGiuroll": "Giuroll をお願いする",
    "msg.inviteCasual": "カジュアル対戦に誘う",
    "msg.typeGiurollRequest": "Giuroll リクエスト",
    "msg.typeCasualInvite": "カジュアル対戦のお誘い",
    "msg.hostDefault": "ホスト",
    "msg.toastAcceptGiuroll":
      "ホスト {name} さんが Giuroll リクエストを承諾しました",
    "msg.toastAcceptCasual":
      "ホスト {name} さんがカジュアル対戦のお誘いを承諾しました",
    "msg.toastDecline":
      "ホスト {name} さん: ごめんなさい（{reqLabel}は見送り）",

    // err (API / server error strings)
    "err.unknown": "エラーが発生しました",
    "err.invalidSession": "セッションが無効または期限切れです",
    "err.loginRequired": "ログインが必要です",
    "err.discordLoginRequired": "Discord ログインが必要です",
    "err.discordNotConfigured": "Discord ログインが設定されていません",
    "err.databaseNotConfigured": "データベースが設定されていません",
    "err.postNotFound": "募集が見つかりません",
    "err.invalidOwnerToken": "オーナートークンが無効です",
    "err.notFound": "見つかりません",
    "err.loginRequestExpired": "ログイン要求の有効期限が切れました",
    "err.invalidPort": "ポート番号が無効です",
    "err.codeExpired": "コードの有効期限が切れました",
    "err.userNotFound": "ユーザーが見つかりません",
    "err.rankAlreadyLocked": "開始ランクは既に確定しています",
    "err.rankChangeUsed": "一度限りのランク変更は既に使用済みです。ページを再読み込みしてください。",
    "err.rankChangePh": "現在Phのユーザーは手動でランクを変更できません。",
    "err.rankChooseFirst": "先に開始ランクを選択してください。",
    "err.rankUnchanged": "現在と同じランクです。変更権は消費されていません。",
    "err.rankChangeUnavailable": "ランク変更を利用できません。ページを再読み込みしてください。",
    "err.invalidStreamUrl":
      "配信 URL は YouTube・Twitch・ニコニコのいずれかである必要があります",
    "err.tooManyCreateRequests": "作成リクエストが多すぎます",
    "err.tooManyActivePosts": "アクティブな募集が多すぎます",
    "err.cannotMessageOwnPost": "自分の募集にはメッセージを送れません",
    "err.giurollAlreadyEnabled": "Giuroll は既に有効です",
    "err.notRankedPost": "ランクマ募集ではありません",
    "err.messageCooldown": "しばらく待ってからメッセージを送ってください",
    "err.messageNotFound": "メッセージが見つかりません",
    "err.alreadyReplied": "既に返信済みです",
    "err.emptyBody": "本文が空です",
    "err.replayTooLarge": "リプレイが大きすぎます",
    "err.clientOutdated":
      "このクライアントバージョンはサポートされていません。asobby を更新してください",
    "err.invalidTskDatabase": "天則観 DB が不正です: {reason}",
    "err.tooManyTskRows": "天則観 DB の行数が多すぎます",
    "err.tskDatabaseTooLarge": "天則観 DB が大きすぎます",
    "err.notSqliteDatabase": "SQLite データベースではありません",
    "err.addrMustBeIpv4":
      "アドレスは IPv4:port 形式である必要があります（ゲームは IPv6 非対応）",
    "err.hostNotReachable": "ホストに接続できません",
    "err.autopunchHostNotReachable":
      "Autopunch 経由でホストに接続できません（Autopunch は起動していますか？）",

    // guide
    "guide.pageTitle": "asobby - 使い方",
    "guide.title": "使い方",
    "guide.subtitle": "Windows クライアント",
    "guide.sectionQuick": "まずはこれだけ（3 ステップ）",
    "guide.basicLead": "asobby は、非想天則のホスト募集を自動で Web ロビーに掲載するツールです。",
    "guide.quickStep1Title": "クライアントを起動",
    "guide.quickStep1Desc":
      "ウィンドウは開かず、タスクトレイ（画面右下）に常駐します。起動すると「トレイに常駐しています」という通知が出ます。",
    "guide.quickStep2Title": "Discord でログイン",
    "guide.quickStep2Desc":
      "トレイアイコンをクリックしてメニューを開き、「Discord でログイン」を選びます。",
    "guide.quickStep3Title": "天則でホストを立てる",
    "guide.quickStep3Desc":
      "ホスト待機を検知すると、自動でロビーに募集が掲載されます。掲載のための操作は不要です。",
    "guide.sectionSetup": "はじめてのセットアップ",
    "guide.setupDl":
      "GitHub Releases から asobby.exe をダウンロードします（このページ右上の「クライアント DL」からも開けます）。インストールは不要で、exe を実行するだけです。",
    "guide.setupAv":
      "初回実行時に Windows Defender などの警告が出ることがあります。対処方法は下の「ウイルス対策ソフトの警告について」を参照してください。",
    "guide.setupTray":
      "起動するとタスクトレイに常駐します。アイコンが見当たらないときは、時計の近くにある △ ボタンを押すと隠れているアイコンが表示されます。",
    "guide.setupLogin":
      "トレイアイコンをクリックしてメニューを開き、「Discord でログイン」を選びます。ブラウザが開くので、Discord アカウントで認可してください。",
    "guide.setupAutopunch":
      "ポート開放していない場合は、メニューの「ツール」欄から Autopunch の exe を指定して起動してください。ポート開放なしで対戦できるようになります。",
    "guide.sectionTray": "トレイメニューの見方",
    "guide.trayLead":
      "トレイアイコンを左クリックまたは右クリックするとメニューが開きます。全体の構成は次のとおりです。",
    "guide.mock.status": "待機中 - ホストを立てると自動投稿",
    "guide.mock.login": "Discord でログイン",
    "guide.mock.headerLobby": "─── ロビー ───────────",
    "guide.mock.headerStats": "─── 戦績 ───────────",
    "guide.mock.headerSettings": "─── 設定 ───────────",
    "guide.mock.headerTools": "─── ツール ───────────",
    "guide.mock.sessionScoreSettings": "勝敗数通知の設定...",
    "guide.mock.toolAutopunch": "autopunch を設定 / 起動",
    "guide.mock.toolGiuroll": "giuroll を設定 / 起動",
    "guide.mock.toolSoku": "天則 (soku) を設定 / 起動",
    "guide.mock.lang": "言語 / Language",
    "guide.mock.version": "バージョン v0.8.x",
    "guide.mock.quit": "終了",
    "guide.mock.note1":
      "一番上の行は現在の状態表示です。グレーの行は情報表示で、クリックしても何も起きません。",
    "guide.mock.note2":
      "「─── ロビー ───」のような罫線付きの行は、セクションの見出し（区切りラベル）です。ボタンではないので押せません。",
    "guide.mock.note3":
      "✓ が付く項目は ON / OFF のスイッチです。クリックするたびに切り替わります。",
    "guide.mock.note4":
      "「›」が付く項目は、カーソルを乗せるとサブメニュー（選択肢）が開きます。",
    "guide.mock.caption":
      "図はメニュー構成のイメージです。ログイン状態や動作状況によって、表示される項目・文言は多少変わります。",
    "guide.basicFail":
      "接続できない場合（ポート未開放・Autopunch 未設定など）は募集されず、トースト通知で「募集に失敗しました: ポート開放または autopunch を確認してください」と知らせます。",
    "guide.basicLogin":
      "asobby の利用（募集の自動投稿・Web ロビー・戦績・チャットなど）には、トレイメニューから Discord ログインが必要です。",
    "guide.sectionWebLobby": "Web ロビーの使い方",
    "guide.webLobbyIntro":
      "Web ロビー (asobby.com) では、募集一覧の閲覧に加えて、ホストへの定型メッセージ送信とロビーチャットが使えます（要 Discord ログイン）。",
    "guide.webLobby.send.name": "「✉ 送る ▾」ボタン（ホストへの定型メッセージ）",
    "guide.webLobby.send.desc1":
      "募集行の右端にある「✉ 送る ▾」を押すと選択肢が開き、ホストのクライアントへトースト通知でメッセージを届けられます。ホストが承諾 / 拒否すると、その結果があなたのロビー画面に通知されます。",
    "guide.webLobby.send.desc2":
      "選択肢は募集の状態に応じて変わります: 「Giuroll をお願いする」はホストが Giuroll 未使用のときだけ、「カジュアル対戦に誘う」はランクマ募集のときだけ表示されます。送れる選択肢がない募集（Giuroll 使用中のカジュアル募集など）にはボタン自体が表示されません。",
    "guide.webLobby.send.desc3":
      "同じ募集には 1 分に 1 回まで送信できます（送信後はボタンが「待機中」になります）。",
    "guide.webLobby.unreachable.name": "「⚠ 凸れない?」バッジ",
    "guide.webLobby.unreachable.desc":
      "募集中もサーバーがホストへの到達確認を続けており、連続で失敗すると行が薄くなり「⚠ 凸れない?」バッジが付きます（ポート開放や AutoPunch が切れた等）。到達が回復すると自動で元に戻ります。",
    "guide.webLobby.chat.name": "ロビーチャット",
    "guide.webLobby.chat.desc":
      "画面下部のチャットは全員共通の 1 チャンネルです（言語問わずどうぞ）。@名前 で相手をメンションでき、メンションされた相手にはバッジで知らされます。感想戦や募集の相談にも使えます。",
    "guide.sectionRanked": "ランクマの仕様",
    "guide.rankedIntro":
      "ランクマ募集で、同じランク帯の Discord ログイン済み相手と対戦すると、条件を満たす対戦はランクマとして記録されます。",
    "guide.rankedManualChange": "開始ランクの初回選択とは別に、「プロフィール編集」ページ下部の「ランクを変更する（1回のみ）」からE・N・Ex・H・Lへ一度だけ変更できます。現在Phの方は利用できません。戦績は残り、昇降格の50戦集計は変更後から始め直します。",
    "guide.rankedSessionLimit":
      "同じ相手との連続対戦では、ランクマとして数えられるのは最初の 5 戦までです。6 戦目以降はカジュアル扱いになります（募集タイプがランクマのままでも）。",
    "guide.rankedGuestReset":
      "相手が切断したり、別の人が入ったりするとセッションが切り替わり、対戦カウントがリセットされます。一度 5 戦終えた相手でも、間に別の人が入ったあとなら、再びランクマ 5 戦が可能です。",
    "guide.rankedEval":
      "昇格・降格は、現在のランク帯における直近 50 戦の勝率で判定します（50 戦揃ってから判定されます）。",
    "guide.rank.colRank": "ランク",
    "guide.rank.colPromote": "昇格条件",
    "guide.rank.colDemote": "降格条件",
    "guide.rank.none": "—",
    "guide.rank.e.promote": "勝率 50% 以上 → N",
    "guide.rank.n.promote": "勝率 50% 以上 → Ex",
    "guide.rank.ex.promote": "勝率 60% 以上 → H",
    "guide.rank.ex.demote": "勝率 20% 未満 → N",
    "guide.rank.h.promote": "勝率 60% 以上 → L",
    "guide.rank.h.demote": "勝率 20% 未満 → Ex",
    "guide.rank.l.promote": "勝率 70% 以上 → Ph",
    "guide.rank.l.demote": "勝率 20% 未満 → H",
    "guide.rank.ph.promote": "昇格なし",
    "guide.rank.ph.demote": "降格なし",
    "guide.rankedPh":
      "Ph 帯ではランクの昇降格はありません。Ph 同士のランクマ対戦では、キャラごとのレート（TrueSkill）が更新されます。",
    "guide.rankedChecklistTitle": "ランクマにならないときのチェックリスト",
    "guide.rankedChecklistLead":
      "ランクマ募集で対戦したのに戦績がカジュアル扱いになる場合は、次を順に確認してください。",
    "guide.rankedCheck1":
      "募集タイプが「ランクマ」になっていますか？（トレイメニューの「募集タイプ切替」で確認できます）",
    "guide.rankedCheck2":
      "自分も相手も Discord ログインしていますか？（未ログインの相手との対戦はカジュアル記録になります）",
    "guide.rankedCheck3":
      "相手は自分と同じランク帯ですか？（違う帯との対戦はカジュアル記録になります）",
    "guide.rankedCheck4":
      "同じ相手との 6 戦目以降ではないですか？（30 分以上空けるか、間に別の相手と対戦するとリセットされます）",
    "guide.rankedCheck5":
      "自分も相手も最新版クライアントですか？（古い版では正しく記録されないことがあります）",
    "guide.sectionStats": "戦績の管理",
    "guide.statsIntro":
      "対戦結果はクライアント側にも保存され、Discord ログイン後にサーバーとも同期されます（トレイの「戦績をサーバーと同期」、または Web 戦績ページ）。",
    "guide.statsClient": "クライアントの「戦績を見る...」— PC 内の記録をウィンドウで閲覧",
    "guide.statsWeb":
      "Web の戦績ページ (/stats) — サーバー上の記録を閲覧（要 Discord ログイン）",
    "guide.statsFilterLead":
      "どちらも、次の表の行をクリックすると対戦履歴が絞り込まれます。組み合わせて使うと、知りたい情報にすぐたどり着けます。",
    "guide.statsFilterMyChar": "自キャラ別 — 自分が使ったキャラでフィルタ",
    "guide.statsFilterOppChar": "相手キャラ別 — 相手キャラでフィルタ",
    "guide.statsFilterOppProfile": "相手プロファイル別 — 相手のプロファイル名でフィルタ",
    "guide.statsFilterNote":
      "フィルタは対戦履歴・集計の両方に反映されます。チップの × または「クリア」で解除できます。",
    "guide.sectionHighPing": "高 Ping 警告",
    "guide.highPingIntro":
      "ロビー閲覧者がホストへ接続する際の Ping を監視し、しきい値を超えたときにホスト PC へトースト通知します。対戦前に回線状況を把握するための機能です。",
    "guide.highPingWhen":
      "ゲストが接続したあとだけ判定します。募集中（ゲスト未接続）の間は警告しません。",
    "guide.highPingGuest":
      "警告を送れるのは、接続中のゲスト本人（Discord ログイン済み）だけです。他の閲覧者の Ping では通知されません。",
    "guide.highPingThreshold":
      "デフォルトのしきい値は通常 60ms、Giuroll 使用ホストは 100ms です。Giuroll ホストかどうかで自動的に使い分けます。",
    "guide.highPingSettings":
      "ON/OFF としきい値 (ms) は「投稿設定...」で変更できます。トレイメニューの「高 Ping 警告」チェックでも ON/OFF を切り替えられます（しきい値は投稿設定側）。",
    "guide.highPingLobby":
      "Web ロビーの Ping 列は、閲覧者 PC で asobby クライアントが起動しているときだけ表示されます。緑 (良好) / 黄 (しきい値の 75% 以上) / 赤 (しきい値以上) で色分けされます。",
    "guide.highPingBrowserTitle": "ブラウザのローカル接続許可（Ping 列）",
    "guide.highPingBrowserIntro":
      "Ping 列は Web ロビー (asobby.com) から、閲覧者 PC 上の asobby クライアント API (127.0.0.1:49152) へ接続して測定します。",
    "guide.highPingBrowserPrompt":
      "Chrome / Edge 142 以降では、初回アクセス時にブラウザが「ローカル ネットワークへのアクセス」（127.0.0.1 の場合は「ループバック ネットワークへのアクセス」）の許可を求めます。「許可」を選ぶと Ping 列が使えます。",
    "guide.highPingBrowserStepsTitle": "誤ってブロックした場合の再許可",
    "guide.highPingBrowserStep1":
      "asobby.com のロビーを開いた状態で、アドレスバー左の鍵（または調整）アイコン → 「サイトの設定」",
    "guide.highPingBrowserStep2":
      "「ローカル ネットワークへのアクセス」（または「ループバック ネットワークへのアクセス」）を「許可」に変更",
    "guide.highPingBrowserStep3":
      "ページを再読み込みするか、ロビー上部の「接続を再試行」を押す",
    "guide.highPingBrowserNote":
      "クライアント未起動の場合も Ping は「—」のままです。asobby トレイアイコンが表示されているかも確認してください。",
    "guide.sectionVpn": "VPN 利用時の注意",
    "guide.vpnIntro":
      "asobby は公開 IP と UDP 到達性を使ってロビー掲載・接続確認を行います。VPN 利用時は経路が分かれると、トレイは「募集中」でも Web ロビーに載らないことがあります。",
    "guide.vpnHostPostTitle": "ホストでロビーに載らないとき",
    "guide.vpnHostPost1":
      "対戦・募集中は VPN を OFF にするか、asobby クライアントと非想天則を VPN の除外リスト（スプリットトンネル）に入れてください。",
    "guide.vpnHostPost2":
      "UDP が遮断される VPN では AutoPunch の起動が必要です。直接接続できない環境では AP 表示（❓）になることがあります。",
    "guide.vpnHostPost3":
      "通知が「サーバーへ接続できません」の場合は HTTPS / VPN 回線、「接続確認が取れません」の場合は UDP 到達性の問題です。",
    "guide.vpnRankedTitle": "ランクマ・ゲスト同定",
    "guide.vpnRanked":
      "API 通信 IP と天則 P2P の IP が一致しないと、相手が未ログイン扱いになりランクマにならないことがあります。対戦中は VPN 設定を変えないでください。",
    "guide.vpnLimitation":
      "VPN ON のまま確実に掲載する機能は今後追加予定です。現時点では上記の運用回避が最も確実です。",
    "guide.sectionIcon": "トレイアイコンの色",
    "guide.iconIdle": "灰色 — 待機中。天則でホストを立てると自動投稿を開始します。",
    "guide.iconRecruit": "緑 — 募集中。ロビーに掲載中です。",
    "guide.iconBattle": "橙 — 対戦中。ゲストが接続した状態です。",
    "guide.iconStatus": "メニュー最上部のステータス行にも、同じ状態がテキストで表示されます。",
    "guide.sectionMenu": "メニュー項目リファレンス",
    "guide.menuLead": "実際のメニューと同じ並び順で説明します。",
    "guide.menuGroup.top": "メニュー上部（共通）",
    "guide.menuGroup.lobby": "─── ロビー ───（募集の設定）",
    "guide.menuGroup.stats": "─── 戦績 ───",
    "guide.menuGroup.settings": "─── 設定 ───",
    "guide.menuGroup.tools": "─── ツール ───",
    "guide.menuGroup.other": "メニュー下部（その他）",
    "guide.menu.openLobby.name": "ロビーページを開く",
    "guide.menu.openLobby.desc":
      "Web ロビーをブラウザで開きます。募集一覧の閲覧・ロビーチャット・相手への定型メッセージ送信ができます（要 Discord ログイン）。",
    "guide.menu.settings.name": "投稿設定...",
    "guide.menu.settings.desc":
      "募集モード（カジュアル / ランクマ）、コメント候補、配信 URL 候補、高 Ping 警告 (ON/OFF・通常 60ms / Giuroll 100ms) を設定します。OK でサーバーへ反映されます。",
    "guide.menu.pingWarn.name": "高 Ping 警告",
    "guide.menu.pingWarn.desc":
      "高 Ping 警告の ON/OFF を切り替えます。しきい値 (ms) の変更は「投稿設定...」から行います。",
    "guide.menu.stats.name": "戦績を見る...",
    "guide.menu.stats.desc":
      "PC 内に保存した対戦記録をウィンドウで表示します。フィルタやソートで自分の戦績を確認できます。",
    "guide.menu.syncStats.name": "戦績をサーバーと同期",
    "guide.menu.syncStats.desc":
      "ローカル戦績とサーバー上の記録を双方向に同期します（要 Discord ログイン）。",
    "guide.menu.postType.name": "募集タイプ切替",
    "guide.menu.postType.desc":
      "カジュアルとランクマを切り替えます。いずれの募集も Discord ログインが必要です。",
    "guide.menu.comment.name": "コメント切替",
    "guide.menu.comment.desc":
      "ロビーに表示するコメント文を、投稿設定で登録した候補から選びます。",
    "guide.menu.stream.name": "配信URL切替",
    "guide.menu.stream.desc":
      "YouTube / Twitch / ニコニコの配信 URL を候補から選び、ロビーに表示します。",
    "guide.menu.pause.name": "ロビー自動投稿を一時停止",
    "guide.menu.pause.desc":
      "asobby.com への自動投稿だけを止めます。天則の検知・到達性チェックは継続します（30 分 / 1 時間 / 3 時間 / 許可するまで、または今すぐ再開）。",
    "guide.menu.copyAddr.name": "ホスト時に IP:Port と使用ツールをコピー",
    "guide.menu.copyAddr.desc":
      "ON にすると、募集開始時に接続アドレスと Giuroll / AutoPunch など必要な使用ツールをクリップボードへコピーします（直結可能なら AutoPunch は含めません）。",
    "guide.menu.reply.name": "リクエストに返信",
    "guide.menu.reply.desc":
      "ロビー閲覧者から Giuroll 使用依頼やカジュアルお誘いが届いたとき、承諾 / 拒否で返信します。未返信があるときだけ表示されます。",
    "guide.menu.discord.name": "Discord でログイン / ログアウト",
    "guide.menu.discord.desc":
      "asobby 全般に必要な Discord アカウント連携です。ログアウト後の再ログインではアカウント選択画面が開きます。",
    "guide.menu.tools.name": "Autopunch / Giuroll / 天則 (soku)",
    "guide.menu.tools.desc":
      "各ツールのパス設定・起動・停止です。初回は exe の場所を指定します。Autopunch はポート開放なしで接続可能にするために使います。",
    "guide.menu.update.name": "更新をダウンロード",
    "guide.menu.update.desc":
      "新しいクライアント版が公開されているときだけ表示され、GitHub の Release ページを開きます。",
    "guide.menu.log.name": "ログを開く",
    "guide.menu.log.desc":
      "asobby.log をエディタで開き、検知状態やエラーの詳細を確認できます。",
    "guide.menu.resetPaths.name": "ツールのパスをリセット",
    "guide.menu.resetPaths.desc":
      "Autopunch / Giuroll / 天則の exe パス設定をクリアします。",
    "guide.menu.replayRefusal.name": "リプレイ保存を拒否",
    "guide.menu.replayRefusal.desc":
      "一定時間、または許可するまで相手からのリプレイ保存を拒否します。サーバーにも設定が同期されます（要 Discord ログイン）。",
    "guide.menu.sessionScore.name": "勝敗数通知",
    "guide.menu.sessionScore.desc":
      "同一相手との連続対戦で、ホスト-クライアント形式の勝敗数 (例: 2-1) をトースト通知します。「勝敗数通知の設定...」で毎戦通知か条件指定ができます。",
    "guide.menu.hotkeys.name": "ショートカットキー (Ctrl+Alt+T/L/R)",
    "guide.menu.hotkeys.desc":
      "よく使う操作をゲーム中でもキーボードから切り替えられます（v0.8.0 以降）。Ctrl+Alt+T = 募集タイプ切替、Ctrl+Alt+L = ロビー自動投稿の一時停止/再開、Ctrl+Alt+R = リプレイ保存拒否の切替。切替結果はトーストで通知されます。他のアプリと競合する場合はこの項目で OFF にできます。",
    "guide.menu.lang.name": "言語 / Language",
    "guide.menu.lang.desc":
      "クライアント UI とトースト通知の表示言語（日本語 / English）を切り替えます。設定は PC 内に保存され、次回起動後も維持されます。",
    "guide.menu.quit.name": "終了",
    "guide.menu.quit.desc":
      "クライアントを終了します。募集中の投稿は閉じられます。",
    "guide.sectionWinNotify": "Windows の通知設定",
    "guide.winNotifyIntro":
      "asobby クライアントは、募集失敗・高 Ping 警告・勝敗数・リクエストなどを Windows のトースト通知で知らせます。ゲーム中（フルスクリーン）でも見逃しにくくするため、Windows 側の設定を整えることをおすすめします。",
    "guide.winNotifyDuration":
      "【約 7 秒で自動的に消えます】通知バナーは画面右下に短時間表示されたあと引っ込みます。内容は Win + N の通知センターから後から確認できます。",
    "guide.winNotifyPriorityLead":
      "とくに非想天則をフルスクリーンで遊ぶときは、「優先通知」に asobby を登録しておくことをおすすめします。おやすみモード中でも重要な通知が届きやすくなります。",
    "guide.winNotifyWin11Title": "Windows 11 — 優先通知を設定する",
    "guide.winNotifyWin11Step1":
      "設定 → システム → 通知 → 「優先通知を設定する」を開きます。",
    "guide.winNotifyWin11Step2":
      "「アプリ」で アプリの追加 を押し、一覧から asobby を選びます（初回通知後に一覧へ出る場合があります）。",
    "guide.winNotifyWin11Step3":
      "同じ画面で asobby の通知がオンになっていることを確認します。",
    "guide.winNotifyScreenshotAlt":
      "Windows 11 の優先通知を設定する画面。アプリの追加ボタンから asobby を登録する。",
    "guide.winNotifyScreenshotCaption":
      "Windows 11 — システム → 通知 → 優先通知を設定する",
    "guide.winNotifyImportant":
      "ホスト接続の失敗（ポート未開放など）だけ、asobby 側で「重要な通知」扱いになります。それ以外の通知は通常表示です。",
    "guide.winNotifyWin10":
      "Windows 10 の場合は、設定 → システム → 通知 → 集中モード で、ゲーム中・全画面アプリ中に自動でオンになるルールをオフにし、asobby の通知を許可してください。",
    "guide.sectionAv": "ウイルス対策ソフトの警告について",
    "guide.avIntro":
      "asobby クライアント (PyInstaller one-file exe) はコード署名がないため、Windows Defender などが誤検知（偽陽性）することがあります。asobby 自体にマルウェアは含まれていません。",
    "guide.avOpenSource":
      "ソースコードは https://github.com/stanak/asobby で公開されています。不安な場合は Actions のビルドログと照合するか、ご自身でビルドしてください。",
    "guide.avAllowTitle": "Windows Defender で許可する",
    "guide.avAllowStep1":
      "「ウイルスと脅威の防止」→「保護の履歴」を開き、asobby の検出項目を選びます。",
    "guide.avAllowStep2":
      "「操作」→「デバイス上で許可する」を選びます。",
    "guide.avAllowStep3":
      "再度 GitHub Releases から asobby.exe をダウンロードして実行します。",
    "guide.avReport":
      "Microsoft への誤検知報告: https://www.microsoft.com/en-us/wdsi/filesubmission から exe をアップロードし、「誤検知」と申告すると、今後の定義更新で改善されることがあります。",
    "guide.sectionNotify": "主な通知",
    "guide.notifyLangLead":
      "トースト通知の文言は、トレイメニュー「言語 / Language」で選んだ表示言語（日本語 / English）に従います。Web ロビー (asobby.com) の言語切替とは別設定です。",
    "guide.notifyPostFailed":
      "募集失敗 — サーバーから接続確認が取れません。ポート転送・Autopunch・ファイアウォールを確認してください。",
    "guide.notifyLogin":
      "ログインが必要 — 募集の自動投稿などを行う前に Discord ログインしてください。",
    "guide.notifyCasual":
      "カジュアル扱い — ランクマ募集でも、相手が未ログインまたはランク帯不一致だと戦績はカジュアルになります。",
    "guide.notifyUpdate":
      "更新あり — 新しい exe が公開されたとき。トレイからダウンロードできます。",
    "guide.notifyHighPing":
      "高 Ping 警告 — 接続中ゲストの Ping がしきい値以上のとき、ホスト PC にトースト通知します（例: 「○○ さんからの Ping が 80ms です (警告: 60ms 以上)」）。",
    "guide.notifySessionScore":
      "勝敗数 — 同一相手との連戦で、ホスト-クライアント形式 (例: 「勝敗数 2-1 (ホスト-クライアント)」) を通知します。",
    "guide.notifyRequest":
      "リクエスト — ロビー閲覧者から Giuroll 使用依頼やカジュアルお誘いが届いたとき。ボタン付きトーストで承諾 / 拒否できます。",
    "guide.notifySync":
      "戦績同期 — 手動同期の開始・完了・失敗を通知します（例: 「戦績を同期しました（取得 3 件 / 送信 1 件）」）。",
    "guide.notifySessionExpired":
      "セッション期限切れ — Discord ログインの有効期限が切れたとき。再ログインを促します。",
    "guide.notifyDiscordLogin":
      "Discord ログイン — 成功・タイムアウト・失敗時に通知します。",
    "guide.notifyReplayRefusal":
      "リプレイ保存拒否 — 拒否の開始・解除を通知します。",
    "guide.notifyMemoryAccess":
      "メモリ読取不可 — 天則が管理者権限で動いているなど、検出はできたが戦績取得に必要なメモリが読めないときに通知します。",
  };

  const en = {
    // nav
    "nav.lobby": "Lobby",
    "nav.stats": "Stats",
    "nav.replays": "Replay search",
    "nav.frameData": "Frame data",
    "nav.clientDownload": "Download client",
    "nav.guide": "Guide",
    "nav.settings": "Settings",
    "nav.support": "Support us",
    "nav.feedback": "Feedback",
    "nav.privacy": "Privacy policy",
    "common.privacyHint": "Information collected, visibility, retention and stopping use",

    "clientUpdate.banner": "Windows client v{version} is available",
    "clientUpdate.download": "View on GitHub",
    "clientUpdate.dismiss": "Dismiss",
    "common.appName": "asobby",
    "common.loading": "Loading…",
    "common.loadFailed": "Failed to load",
    "common.networkError": "Network error",
    "common.errorWithStatus": "Error ({status})",
    "common.errorWithStatusDetail": "Error ({status}): {detail}",
    "common.copied": "Copied",
    "common.clickToCopy": "Click to copy",
    "common.noData": "No data",
    "common.more": "Load more",
    "common.upload": "Upload",
    "common.clearAll": "Clear all",
    "common.removeFilter": "Remove",
    "common.vs": " vs ",
    "common.vsLower": "vs ",
    "common.unknown": "(unknown)",
    "common.hostWaiting": "Waiting",
    "common.hostConnected": "Connected",
    "common.hostUnknown": "Status unknown",
    "lobby.rankStatus.unset": "Not set",
    "lobby.rankStatus.initial": "Initial rank",
    "lobby.rankStatus.provisional": "Provisional · {n} games",
    "lobby.rankStatus.ranked": "{n} ranked games",
    "lobby.rankStatus.unknown": "History unknown",
    "lobby.rankStatusTitle.unset": "No starting rank chosen and 0 ranked games. No evaluation based on ranked results yet.",
    "lobby.rankStatusTitle.initial": "Starting rank set; 0 ranked games. No evaluation based on match results yet.",
    "lobby.rankStatusTitle.provisional": "{n} lifetime ranked games, below the 50 required for the first promotion/demotion evaluation.",
    "lobby.rankStatusTitle.ranked": "{n} lifetime ranked games, at least 50 recorded. This does not guarantee skill or the accuracy of the current rank.",
    "lobby.rankStatusTitle.unknown": "Ranked history is unavailable, not necessarily unconfigured or zero games.",
    "common.none": "(none)",
    "common.unspecified": "(any)",
    "common.countItems": "{n} posts",
    "common.totalGames": "{n} matches total",
    "common.failed": "Failed",
    "common.dl": "DL",
    "common.stream": "▶ Stream",
    "common.connecting": "Connecting…",
    "common.reconnecting": "Reconnecting…",
    "common.realtimeUpdating": "Live updates",
    "common.onlineCount": "{n} online",
    "common.onlineCountTitle": "People currently viewing asobby.com",
    "common.discordLoginRequired": "Discord login required",
    "common.loginGateClientHint":
      'Log in from the asobby client (tray menu "Log in with Discord").',
    "common.resultWin": "W",
    "common.resultLoss": "L",
    "common.badgeGiu": "Giu",
    "common.badgeAp": "AP",
    "common.badgeUncertainTitle":
      "Connection may fail due to NAT type",
    "common.badgeUnreachable": "⚠ Unreachable?",
    "common.unreachableTitle":
      "Repeated reachability checks are failing. This host may not be joinable right now (port forwarding or AutoPunch may have stopped)",
    "common.sortAsc": " ▲",
    "common.sortDesc": " ▼",

    "auth.loginOk": "Login complete",
    "auth.loginFail": "Login failed",
    "auth.closeTab": "You may close this tab.",
    "auth.cancelled": "Login was cancelled.",
    "auth.discordFailed": "Failed to connect to Discord.",
    "auth.discordUserFailed": "Failed to fetch Discord user info.",
    "auth.discordUserInvalid": "Invalid Discord user info.",
    "auth.loginSuccess": "Logged in as {name}. Return to the app.",

    // lobby
    "lobby.pageTitle": "asobby - Touhou Hisoutensoku lobby",
    "lobby.subtitle": "Touhou Hisoutensoku matchmaking lobby",
    "lobby.rankChoiceTitle":
      "Choose your starting ranked tier (first time only; defaults to N if skipped)",
    "lobby.loginGateLine1": "Discord login is required to view listings.",
    "lobby.loginGateGuide": "New here? Read the guide",
    "lobby.sectionRanked": "Ranked listings",
    "lobby.sectionCasual": "Casual listings",
    "lobby.colMatch": "Match",
    "lobby.colUser": "User",
    "lobby.colRank": "Rank",
    "lobby.colCap": "Require",
    "lobby.colRequire": "Require",
    "lobby.colStream": "Stream",
    "lobby.colComment": "Comment",
    "lobby.colPing": "Ping",
    "lobby.colAddr": "Addr",
    "lobby.emptyRanked": "No ranked listings right now",
    "lobby.emptyCasual": "No casual listings right now",
    "lobby.loggedInAs": "Logged in as {name} ({rank})",
    "lobby.rankConfirm":
      "Set starting rank to {label}. This choice is one-time only. Continue?",
    "players.rankChangeTitle": "Change rank (once only)",
    "players.rankChangeHelp": "In addition to your initial choice, you may change once to E, N, Ex, H or L. Current Ph players are not eligible. Match history is kept; promotion/demotion evaluation restarts with games played after the change.",
    "players.rankChangeConfirm": "Change rank from {current} to {label}? This can only be used once and cannot be undone. Match history is kept; promotion/demotion evaluation restarts after this change. Continue?",
    "players.rankChangeImmediate": "This takes effect immediately after confirmation, separately from saving your profile. Unfinished profile edits are neither saved nor discarded.",
    "players.rankChanged": "Rank changed to {rank}. If you are editing your profile, save those changes separately.",
    "lobby.rankDescEasy": "Recommended for beginners",
    "lobby.rankDescNormal": "Default start · beginners and up",
    "lobby.rankDescEx": "Intermediate tier",
    "lobby.rankDescHard": "Intermediate and up",
    "lobby.rankDescLuna": "Advanced and up",

    "lobby.chatTitle": "Lobby chat (post-match chat welcome)",
    "lobby.chatPlaceholder": "Type a message (@ to mention)",
    "lobby.chatSend": "Send",
    "lobby.chatHide": "Hide lobby chat",
    "lobby.chatShow": "Show lobby chat",
    "lobby.chatEmpty": "No messages yet",
    "lobby.chatExternal": "External",
    "lobby.chatCooldown": "Please wait before sending another message",
    "lobby.pingUnavailable": "—",
    "lobby.pingClientRequired":
      "Run the asobby client on your PC and allow localhost access in your browser to show ping",
    "lobby.pingBannerTitle": "Extra setup is required to show the Ping column",
    "lobby.pingBannerBody":
      "The lobby talks to the asobby client on your PC (127.0.0.1) to measure ping. On first use, your browser asks for Local network access.",
    "lobby.pingBannerDenied":
      "Your browser is blocking local connections. Open site settings from the lock icon → set Local network access (or Loopback network access) to Allow, then retry.",
    "lobby.pingBannerChecklist":
      "Check: (1) the asobby client is running (2) your browser allows connections to localhost",
    "lobby.pingBannerRetry": "Retry connection",
    "lobby.pingBannerRetrying": "Checking…",
    "lobby.pingBannerGuide": "Full instructions (guide)",
    "lobby.pingProbeFailed":
      "UDP probe from your PC failed (check Autopunch, port forwarding, or host waiting screen)",
    "lobby.pingThresholdHint": "Warning threshold: {threshold}ms",

    // stats
    "stats.pageTitle": "asobby - Stats",
    "settings.pageTitle": "asobby - Settings",
    "settings.title": "asobby Settings",
    "settings.subtitle": "Notifications & display",
    "settings.gateLine1": "Discord login is required to change settings",
    "settings.faviconSection": "Tab favicon notifications",
    "settings.faviconHint":
      "When the lobby has matching recruitment from others, colored dots appear on the tab icon. Ping filters work only while the desktop client is running.",
    "settings.legendRanked": "Blue — ranked",
    "settings.legendCasual": "Green — casual",
    "settings.rankedEnabled": "Notify for ranked posts",
    "settings.rankedSameBand": "Ranked posts in my band only",
    "settings.casualEnabled": "Notify for casual posts",
    "settings.excludeInBattle": "Exclude posts already in battle",
    "settings.maxPingMs": "Max Ping (ms)",
    "settings.requirePing": "Skip posts when Ping is unavailable",
    "settings.save": "Save",
    "settings.saving": "Saving…",
    "settings.saved": "Saved",
    "settings.saveFailed": "Failed to save",
    "feedback.pageTitle": "asobby - Feedback",
    "feedback.subtitle": "Feedback & bug reports",
    "feedback.title": "Feedback form",
    "feedback.lead": "Send bug reports, feature requests, or other feedback. Admins will review your message.",
    "feedback.loginRequired": "Discord login is required to send feedback",
    "feedback.categoryLabel": "Category",
    "feedback.categoryBug": "Bug",
    "feedback.categoryFeature": "Feature request",
    "feedback.categoryOther": "Other",
    "feedback.textLabel": "Message",
    "feedback.textPlaceholder": "Describe your feedback…",
    "feedback.submit": "Send",
    "feedback.sent": "Sent. Thank you!",
    "feedback.cooldown": "Please wait {sec} seconds before sending again",
    "feedback.bugNote": "For bug reports, please use the latest Windows client and describe steps to reproduce and symptoms in detail.",
    "stats.title": "asobby Stats",
    "stats.subtitle": "Touhou Hisoutensoku match history",
    "stats.loadingMatches": "Loading match data…",
    "stats.gateLine1": "Discord login is required to view stats",
    "stats.resync": "Resync with server",
    "stats.resyncing": "Resyncing…",
    "stats.resyncDone": "Resynced ({n} matches, {time})",
    "stats.resyncFailed": "Resync failed",
    "stats.ranked": "Ranked",
    "stats.filter": "Filters",
    "stats.facetMyChar": "By your character",
    "stats.facetOppChar": "By opponent character",
    "stats.facetOppProfile": "By opponent profile",
    "stats.colChar": "Char",
    "stats.colProfile": "Profile",
    "stats.colGames": "Games",
    "stats.colWins": "W",
    "stats.colLosses": "L",
    "stats.colWinRate": "Win %",
    "stats.colRating": "Rating",
    "stats.history": "Match history",
    "stats.unconfirmed": "Unconfirmed match reports",
    "stats.private": "Only you",
    "stats.reportCount": "{count}",
    "stats.reportsUnavailable": "Unable to load unconfirmed reports. Showing confirmed matches only.",
    "stats.unconfirmedHint": "Your personal stats include reports with a recorded result. Only confirmed matches count toward ranked or public stats. All times are in Japan Standard Time.",
    "stats.reportedTime": "Match ended (device time)",
    "stats.receivedTime": "Received {time}",
    "stats.reportStatus": "Status and reason",
    "stats.reportScore": "Host – guest",
    "stats.draw": "Draw",
    "stats.retry": "Try again",
    "stats.pending": "Pending",
    "stats.conflict": "Conflicting reports",
    "stats.reason.missing_battle_start": "The server could not verify your match start. Resending the result alone cannot confirm this match.",
    "stats.reason.missing_peer_start": "The server could not verify your opponent’s match start.",
    "stats.reason.waiting_for_peer": "Waiting for your opponent’s result.",
    "stats.reason.changed_result": "The resubmitted result differs from the first report.",
    "stats.reason.players_changed": "The profiles changed between the start and end of the match.",
    "stats.reason.result_disagreement": "Reports for this match disagree.",
    "stats.reason.missing_battle_duration": "The report has no match duration.",
    "stats.reason.invalid_battle_duration": "The match duration does not match the server’s records.",
    "stats.reason.legacy_clock_skew_or_delay": "The reported match time and receipt time differ significantly.",
    "stats.reason.legacy_missing_shared_id": "This older report has no shared match ID.",
    "stats.reason.legacy_ambiguous_match": "The server could not identify the match from this older report.",
    "stats.reason.unknown": "The server could not verify this match.",
    "stats.colDateTime": "Date/time",
    "stats.colMyChar": "Your char",
    "stats.colOppChar": "Opp. char",
    "stats.colOppProfile": "Opp. profile",
    "stats.colResult": "Result",
    "stats.colScore": "Score",
    "stats.colRanked": "Ranked",
    "stats.colReplay": "Replay",
    "stats.importTitle": "Import Tensokukan",
    "stats.importDesc":
      "Upload a Tensokukan (tsk) stats DB (.db) to import past matches. Re-uploading the same file will not create duplicates.",
    "stats.selectFile": "Please select a file",
    "stats.importResult":
      "Imported: {imported} / Duplicates skipped: {skippedDup} / Invalid skipped: {skippedInvalid} ({total} rows total)",
    "stats.uploadFailed": "Upload failed",
    "stats.filterMyChar": "Your char: {name}",
    "stats.filterOppChar": "Opponent: {name}",
    "stats.filterOppProfile": "Opp. profile: {profile}",
    "stats.filterDateRange": "Date: {dateFrom} – {dateTo}",
    "stats.dateFrom": "Date (from)",
    "stats.dateTo": "Date (to)",
    "stats.datePresetToday": "Today",
    "stats.datePresetYesterday": "Yesterday",
    "stats.datePresetThisMonth": "This month",
    "stats.datePresetThisYear": "This year",
    "stats.filterHint":
      "Click a character or profile row in the tables below to filter by your character, opponent character, or opponent profile. You can combine multiple filters at once.",
    "stats.rankedOnly": "Ranked only",
    "stats.summaryMain":
      "{games} played · {wins}W {losses}L · win rate {rate}",
    "stats.summaryRecent": "Last {n}: ",
    "stats.summaryRecentPartial": " ({games} games)",
    "stats.currentRank": "Current rank: {rank}",
    "stats.rankedTotalLabel": "Ranked overall:",
    "stats.rankedTotalRecord": "{wins}-{losses}",
    "stats.winRateLabel": "Win rate:",
    "stats.rankedTotalGames": "({games} games)",
    "stats.rankedRecent50": "Last 50: {rate} ({wins}W / {games} games)",

    // replays
    "replays.pageTitle": "asobby - Replay search",
    "replays.title": "asobby Replay search",
    "replays.subtitle": "Touhou Hisoutensoku replay list",
    "replays.searchCriteria": "Search filters",
    "replays.playerName": "Player name",
    "replays.playerPlaceholder": "Profile name / Discord name",
    "replays.char1": "Character 1",
    "replays.char2": "Character 2 (matchup)",
    "replays.dateFrom": "Date (from)",
    "replays.dateTo": "Date (to)",
    "replays.sortOrder": "Sort by",
    "replays.sortDateDesc": "Newest first",
    "replays.sortDateAsc": "Oldest first",
    "replays.sortRankDesc": "Highest rank first",
    "replays.search": "Search",
    "replays.results": "Results",
    "replays.promptSearch": "Enter filters and search",
    "replays.searching": "Searching…",
    "replays.searchFailed": "Search failed",
    "replays.noResults": "No matching replays",
    "replays.resultMeta": "Showing {shown} / {total}",
    "replays.colDateTime": "Date/time",
    "replays.colHost": "Host",
    "replays.colClient": "Client",
    "replays.colResult": "Result",
    "replays.colRanked": "Ranked",
    "replays.colDL": "DL",
    "replays.badgeDiscord": "Discord",
    "replays.badgeProfile": "Profile",

    // msg
    "msg.send": "✉ Send",
    "msg.sent": "✉ Sent",
    "msg.waiting": "✉ Wait",
    "msg.sentOk": "Sent",
    "msg.cooldown": "Please wait before sending again",
    "msg.askGiuroll": "Request Giuroll",
    "msg.inviteCasual": "Invite to casual match",
    "msg.typeGiurollRequest": "Giuroll request",
    "msg.typeCasualInvite": "Casual match invite",
    "msg.hostDefault": "Host",
    "msg.toastAcceptGiuroll": "Host {name} accepted your Giuroll request",
    "msg.toastAcceptCasual": "Host {name} accepted your casual match invite",
    "msg.toastDecline":
      "Host {name}: Sorry ({reqLabel} declined)",

    // err
    "err.unknown": "An error occurred",
    "err.invalidSession": "Invalid or expired session",
    "err.loginRequired": "Login required",
    "err.discordLoginRequired": "Discord login required",
    "err.discordNotConfigured": "Discord login is not configured",
    "err.databaseNotConfigured": "Database is not configured",
    "err.postNotFound": "Listing not found",
    "err.invalidOwnerToken": "Invalid owner token",
    "err.notFound": "Not found",
    "err.loginRequestExpired": "Login request expired",
    "err.invalidPort": "Invalid port",
    "err.codeExpired": "Code expired",
    "err.userNotFound": "User not found",
    "err.rankAlreadyLocked": "Starting rank is already locked",
    "err.rankChangeUsed": "Your one-time rank change has already been used. Reload the page.",
    "err.rankChangePh": "Current Ph players cannot change rank manually.",
    "err.rankChooseFirst": "Choose your starting rank first.",
    "err.rankUnchanged": "This is your current rank. Your one-time change has not been used.",
    "err.rankChangeUnavailable": "Rank change is unavailable. Reload the page.",
    "err.invalidStreamUrl":
      "Stream URL must be YouTube, Twitch, or Niconico",
    "err.tooManyCreateRequests": "Too many create requests",
    "err.tooManyActivePosts": "Too many active listings",
    "err.cannotMessageOwnPost": "Cannot message your own listing",
    "err.giurollAlreadyEnabled": "Giuroll is already enabled",
    "err.notRankedPost": "Not a ranked listing",
    "err.messageCooldown": "Please wait before sending another message",
    "err.messageNotFound": "Message not found",
    "err.alreadyReplied": "Already replied",
    "err.emptyBody": "Empty body",
    "err.replayTooLarge": "Replay too large",
    "err.clientOutdated":
      "This client version is no longer supported; please update asobby",
    "err.invalidTskDatabase": "Invalid Tensokukan DB: {reason}",
    "err.tooManyTskRows": "Too many rows in Tensokukan DB",
    "err.tskDatabaseTooLarge": "Tensokukan DB too large",
    "err.notSqliteDatabase": "Not a SQLite database",
    "err.addrMustBeIpv4":
      "Address must be IPv4:port (the game does not support IPv6)",
    "err.hostNotReachable": "Host not reachable",
    "err.autopunchHostNotReachable":
      "Host not reachable via Autopunch (is Autopunch running?)",

    // guide
    "guide.pageTitle": "asobby - Guide",
    "guide.title": "Guide",
    "guide.subtitle": "Windows client",
    "guide.sectionQuick": "Quick start (3 steps)",
    "guide.basicLead":
      "asobby automatically lists your Hisoutensoku host on the web lobby.",
    "guide.quickStep1Title": "Start the client",
    "guide.quickStep1Desc":
      "No window opens — it lives in the system tray (bottom-right of your screen). A notification tells you it is running in the tray.",
    "guide.quickStep2Title": "Log in with Discord",
    "guide.quickStep2Desc":
      "Click the tray icon to open the menu, then choose \"Log in with Discord\".",
    "guide.quickStep3Title": "Open a host in Hisoutensoku",
    "guide.quickStep3Desc":
      "When hosting is detected, your post appears on the lobby automatically. No extra steps needed.",
    "guide.sectionSetup": "First-time setup",
    "guide.setupDl":
      "Download asobby.exe from GitHub Releases (also linked as \"Client DL\" at the top of this page). No installer — just run the exe.",
    "guide.setupAv":
      "Windows Defender may warn you on first run. See \"About antivirus warnings\" below for how to allow it.",
    "guide.setupTray":
      "Once started, it stays in the system tray. If you cannot find the icon, click the △ button near the clock to reveal hidden icons.",
    "guide.setupLogin":
      "Click the tray icon to open the menu and choose \"Log in with Discord\". Your browser opens to authorize the account.",
    "guide.setupAutopunch":
      "If you have not forwarded your port, set the Autopunch exe path in the Tools section of the menu and launch it. It lets you play without port forwarding.",
    "guide.sectionTray": "Reading the tray menu",
    "guide.trayLead":
      "Left-click or right-click the tray icon to open the menu. The overall layout looks like this.",
    "guide.mock.status": "Idle — start a host to post automatically",
    "guide.mock.login": "Log in with Discord",
    "guide.mock.headerLobby": "─── Lobby ───────────",
    "guide.mock.headerStats": "─── Stats ───────────",
    "guide.mock.headerSettings": "─── Settings ───────────",
    "guide.mock.headerTools": "─── Tools ───────────",
    "guide.mock.sessionScoreSettings": "Win-loss count notification settings...",
    "guide.mock.toolAutopunch": "set / launch autopunch",
    "guide.mock.toolGiuroll": "set / launch giuroll",
    "guide.mock.toolSoku": "set / launch soku (th123)",
    "guide.mock.lang": "Language / 言語",
    "guide.mock.version": "Version v0.8.x",
    "guide.mock.quit": "Quit",
    "guide.mock.note1":
      "The top line shows the current status. Gray lines are information only — clicking them does nothing.",
    "guide.mock.note2":
      "Lines like \"─── Lobby ───\" are section headers (dividers). They are labels, not buttons, so they cannot be clicked.",
    "guide.mock.note3":
      "Items with a ✓ are ON / OFF switches. Each click toggles them.",
    "guide.mock.note4":
      "Items with \"›\" open a submenu with more choices when you hover over them.",
    "guide.mock.caption":
      "This figure is an illustration of the menu layout. Actual items and labels vary slightly with login state and activity.",
    "guide.basicFail":
      "If you are not reachable (no port forwarding, Autopunch not set up, etc.), nothing is posted and a toast says: “Failed to post: check port forwarding or autopunch”.",
    "guide.basicLogin":
      "Discord login from the tray menu is required to use asobby (auto-posting, web lobby, stats, chat, and more).",
    "guide.sectionWebLobby": "Using the web lobby",
    "guide.webLobbyIntro":
      "On the web lobby (asobby.com) you can browse posts, send preset messages to hosts, and use the lobby chat (Discord login required).",
    "guide.webLobby.send.name": "The \"✉ Send ▾\" button (preset messages to hosts)",
    "guide.webLobby.send.desc1":
      "Click \"✉ Send ▾\" at the right end of a post row to open the options and deliver a message to the host's client as a toast notification. When the host accepts or declines, the result is shown on your lobby page.",
    "guide.webLobby.send.desc2":
      "The options depend on the post: \"Request Giuroll\" appears only when the host is not using Giuroll, and \"Invite to casual match\" appears only for ranked posts. If a post has no sendable options (e.g. a casual post already using Giuroll), the button is not shown at all.",
    "guide.webLobby.send.desc3":
      "You can message the same post once per minute (the button shows \"Wait\" after sending).",
    "guide.webLobby.unreachable.name": "\u201c⚠ Unreachable?\u201d badge",
    "guide.webLobby.unreachable.desc":
      "The server keeps checking host reachability while a post is up. If checks fail repeatedly, the row is dimmed and a \u201c⚠ Unreachable?\u201d badge appears (e.g. port forwarding or AutoPunch stopped). It clears automatically once the host is reachable again.",
    "guide.webLobby.chat.name": "Lobby chat",
    "guide.webLobby.chat.desc":
      "The chat at the bottom is a single shared channel for everyone (any language welcome). Mention someone with @name and they will see a badge. Great for post-match talk or coordinating matches.",
    "guide.sectionRanked": "Ranked rules",
    "guide.rankedIntro":
      "On ranked posts, qualifying matches against a logged-in opponent in the same rank band are recorded as ranked.",
    "guide.rankedManualChange": "In addition to your initial rank choice, use “Change rank (once only)” at the bottom of the Edit profile page to change once to E, N, Ex, H or L. Current Ph players are not eligible. Match history is kept; the 50-game evaluation window restarts after the change.",
    "guide.rankedSessionLimit":
      "With the same opponent in one session, only the first 5 matches count as ranked. From the 6th onward they are casual, even if your post stays ranked.",
    "guide.rankedGuestReset":
      "When your opponent disconnects or someone else connects, the session resets and the match counter starts over. After another guest sits in between, you can play up to 5 ranked matches again with the same person.",
    "guide.rankedEval":
      "Promotion and demotion use your win rate over the latest 50 ranked matches in your current band (evaluated once all 50 are recorded).",
    "guide.rank.colRank": "Rank",
    "guide.rank.colPromote": "Promotion",
    "guide.rank.colDemote": "Demotion",
    "guide.rank.none": "—",
    "guide.rank.e.promote": "Win rate ≥ 50% → N",
    "guide.rank.n.promote": "Win rate ≥ 50% → Ex",
    "guide.rank.ex.promote": "Win rate ≥ 60% → H",
    "guide.rank.ex.demote": "Win rate < 20% → N",
    "guide.rank.h.promote": "Win rate ≥ 60% → L",
    "guide.rank.h.demote": "Win rate < 20% → Ex",
    "guide.rank.l.promote": "Win rate ≥ 70% → Ph",
    "guide.rank.l.demote": "Win rate < 20% → H",
    "guide.rank.ph.promote": "No promotion",
    "guide.rank.ph.demote": "No demotion",
    "guide.rankedPh":
      "There is no rank promotion or demotion in Ph. Ranked Ph vs Ph matches update per-character TrueSkill ratings.",
    "guide.rankedChecklistTitle": "Checklist when a match is not recorded as ranked",
    "guide.rankedChecklistLead":
      "If you played on a ranked post but the result was recorded as casual, check the following in order.",
    "guide.rankedCheck1":
      "Is the post type set to Ranked? (Check \"Post type\" in the tray menu.)",
    "guide.rankedCheck2":
      "Are both you and your opponent logged in with Discord? (Matches against logged-out players are recorded as casual.)",
    "guide.rankedCheck3":
      "Is your opponent in the same rank band? (Cross-band matches are recorded as casual.)",
    "guide.rankedCheck4":
      "Is this the 6th or later game against the same opponent? (A 30+ minute break, or a match against someone else in between, resets the count.)",
    "guide.rankedCheck5":
      "Are both clients up to date? (Older versions may fail to record matches correctly.)",
    "guide.sectionStats": "Stats",
    "guide.statsIntro":
      "Match results are stored on the client and synced to the server after Discord login (tray “Sync stats with server” or the web stats page).",
    "guide.statsClient": "Tray “View stats...” — browse records stored on this PC",
    "guide.statsWeb":
      "Web stats page (/stats) — browse server-side records (Discord login required)",
    "guide.statsFilterLead":
      "In both UIs, click a row in the breakdown tables below to filter match history. Combine filters to find what you need quickly.",
    "guide.statsFilterMyChar": "My character — filter by characters you played",
    "guide.statsFilterOppChar": "Opponent character — filter by opponent character",
    "guide.statsFilterOppProfile": "Opponent profile — filter by opponent profile name",
    "guide.statsFilterNote":
      "Filters apply to both history and summaries. Clear them with the chip × or Clear button.",
    "guide.sectionHighPing": "High ping warnings",
    "guide.highPingIntro":
      "Monitors lobby viewers’ ping to your host and shows a toast on your PC when it exceeds your threshold—useful before starting a match.",
    "guide.highPingWhen":
      "Warnings run only after a guest connects. No alerts while you are still recruiting with no guest.",
    "guide.highPingGuest":
      "Only the connected guest (Discord login required) can trigger a warning. Other viewers’ ping does not notify you.",
    "guide.highPingThreshold":
      "Default thresholds are 60ms normally and 100ms for Giuroll hosts. The client picks the Giuroll threshold automatically when Giuroll is in use.",
    "guide.highPingSettings":
      "Turn warnings on/off and set thresholds (ms) in Post settings…. The tray item “High ping warnings” toggles on/off only (thresholds stay in Post settings).",
    "guide.highPingLobby":
      "The lobby Ping column appears only while the asobby client is running on the viewer’s PC. Colors: green (good), yellow (≥75% of threshold), red (≥ threshold).",
    "guide.highPingBrowserTitle": "Browser local network permission (Ping column)",
    "guide.highPingBrowserIntro":
      "The Ping column works by connecting from the web lobby (asobby.com) to the asobby client API on your PC (127.0.0.1:49152).",
    "guide.highPingBrowserPrompt":
      "In Chrome / Edge 142+, the first connection triggers a Local network access prompt (Loopback network access for 127.0.0.1). Choose Allow to enable the Ping column.",
    "guide.highPingBrowserStepsTitle": "If you blocked it by mistake",
    "guide.highPingBrowserStep1":
      "On the asobby.com lobby, click the lock (or tune) icon left of the address bar → Site settings",
    "guide.highPingBrowserStep2":
      "Set Local network access (or Loopback network access) to Allow",
    "guide.highPingBrowserStep3":
      "Reload the page or click Retry connection at the top of the lobby",
    "guide.highPingBrowserNote":
      "Ping stays “—” if the client is not running too. Check that the asobby tray icon is visible.",
    "guide.sectionVpn": "Using a VPN",
    "guide.vpnIntro":
      "asobby uses your public IP and UDP reachability to post to the lobby and verify hosts. With a VPN, split routes can leave the tray showing “recruiting” while the web lobby stays empty.",
    "guide.vpnHostPostTitle": "When your host post does not appear",
    "guide.vpnHostPost1":
      "Turn VPN off while hosting, or add the asobby client and Hisoutensoku to your VPN split-tunnel / bypass list.",
    "guide.vpnHostPost2":
      "If your VPN blocks inbound UDP, start AutoPunch. Direct-only hosts may show AP (❓) on the lobby.",
    "guide.vpnHostPost3":
      "“Could not reach server” points to HTTPS / VPN connectivity; “could not verify your host” points to UDP reachability.",
    "guide.vpnRankedTitle": "Ranked matches and guest identification",
    "guide.vpnRanked":
      "If API traffic and game P2P use different IPs, guests may stay unidentified and matches may count as casual. Do not change VPN settings mid-session.",
    "guide.vpnLimitation":
      "Posting reliably with VPN always on is planned for a future update. For now, the workarounds above are the most reliable.",
    "guide.sectionIcon": "Tray icon colors",
    "guide.iconIdle": "Gray — idle. Start a host in Hisoutensoku to begin auto-posting.",
    "guide.iconRecruit": "Green — recruiting. Your post is live on the lobby.",
    "guide.iconBattle": "Orange — in battle. A guest is connected.",
    "guide.iconStatus": "The status line at the top of the menu shows the same state in text.",
    "guide.sectionMenu": "Menu item reference",
    "guide.menuLead": "Items are described in the same order as the actual menu.",
    "guide.menuGroup.top": "Top of the menu (common)",
    "guide.menuGroup.lobby": "─── Lobby ─── (post settings)",
    "guide.menuGroup.stats": "─── Stats ───",
    "guide.menuGroup.settings": "─── Settings ───",
    "guide.menuGroup.tools": "─── Tools ───",
    "guide.menuGroup.other": "Bottom of the menu (misc)",
    "guide.menu.openLobby.name": "Open lobby page",
    "guide.menu.openLobby.desc":
      "Opens the web lobby in your browser: post list, lobby chat, and preset messages to hosts (Discord login required).",
    "guide.menu.settings.name": "Post settings...",
    "guide.menu.settings.desc":
      "Post mode (casual / ranked), comment presets, stream URL presets, and Ping warning thresholds (default 60ms / Giuroll 100ms). OK applies to the server.",
    "guide.menu.pingWarn.name": "High ping warnings",
    "guide.menu.pingWarn.desc":
      "Toggle high ping warnings on or off. Change thresholds (ms) in Post settings….",
    "guide.menu.stats.name": "View stats...",
    "guide.menu.stats.desc":
      "Opens a window with match history stored on this PC. Filter and sort your records.",
    "guide.menu.syncStats.name": "Sync stats with server",
    "guide.menu.syncStats.desc":
      "Two-way sync between local stats and the server (Discord login required).",
    "guide.menu.postType.name": "Post type",
    "guide.menu.postType.desc":
      "Switch between casual and ranked. All posts require Discord login.",
    "guide.menu.comment.name": "Comment preset",
    "guide.menu.comment.desc":
      "Pick the comment shown on the lobby from presets defined in Post settings.",
    "guide.menu.stream.name": "Stream URL preset",
    "guide.menu.stream.desc":
      "Pick a YouTube / Twitch / Niconico URL from presets to show on the lobby.",
    "guide.menu.pause.name": "Pause auto posting",
    "guide.menu.pause.desc":
      "Stops posting to asobby.com only. Detection and reachability checks keep running (30 min / 1 h / 3 h / until you resume, or resume now).",
    "guide.menu.copyAddr.name": "Copy IP:Port and required tools when hosting",
    "guide.menu.copyAddr.desc":
      "When enabled, copies your host address and required tools (Giuroll, AutoPunch, etc.) when recruiting starts. AutoPunch is omitted when direct connection works.",
    "guide.menu.reply.name": "Reply to requests",
    "guide.menu.reply.desc":
      "Accept or decline Giuroll requests and casual invites from lobby viewers. Shown only while requests are pending.",
    "guide.menu.discord.name": "Log in / Log out (Discord)",
    "guide.menu.discord.desc":
      "Links your Discord account for all asobby features. Re-login opens the account picker.",
    "guide.menu.tools.name": "Autopunch / Giuroll / Hisoutensoku (soku)",
    "guide.menu.tools.desc":
      "Set paths, launch, or stop each tool. Autopunch helps guests connect without manual port forwarding.",
    "guide.menu.update.name": "Download update",
    "guide.menu.update.desc":
      "Shown when a newer client release is available; opens the GitHub Releases page.",
    "guide.menu.log.name": "Open log",
    "guide.menu.log.desc":
      "Opens asobby.log for detection details and errors.",
    "guide.menu.resetPaths.name": "Reset tool paths",
    "guide.menu.resetPaths.desc":
      "Clears saved exe paths for Autopunch, Giuroll, and Hisoutensoku.",
    "guide.menu.replayRefusal.name": "Refuse replay saving",
    "guide.menu.replayRefusal.desc":
      "Refuse opponent replay saving for a period or until you allow it again. Syncs to the server when logged in to Discord.",
    "guide.menu.sessionScore.name": "Win-loss count notifications",
    "guide.menu.sessionScore.desc":
      "Toast the host-client win-loss score (e.g. 2-1) against the same opponent in a streak. Use “Win-loss count notification settings...” for every match or custom rules.",
    "guide.menu.hotkeys.name": "Hotkeys (Ctrl+Alt+T/L/R)",
    "guide.menu.hotkeys.desc":
      "Toggle common actions from the keyboard even during a game (v0.8.0+). Ctrl+Alt+T = switch post type, Ctrl+Alt+L = pause/resume lobby auto-posting, Ctrl+Alt+R = toggle replay-save refusal. Each toggle shows a toast. Turn this item OFF if the keys conflict with another app.",
    "guide.menu.lang.name": "Language / 言語",
    "guide.menu.lang.desc":
      "Switch the client UI and toast notification language (Japanese / English). Saved on this PC and kept after restart.",
    "guide.menu.quit.name": "Quit",
    "guide.menu.quit.desc":
      "Exits the client and closes any active post.",
    "guide.sectionWinNotify": "Windows notification settings",
    "guide.winNotifyIntro":
      "The asobby client uses Windows toast notifications for post failures, high ping warnings, win-loss counts, requests, and more. We recommend adjusting Windows settings so alerts are easier to notice while gaming (including fullscreen).",
    "guide.winNotifyDuration":
      "[Dismisses in about 7 seconds] Toast banners appear briefly at the bottom-right, then slide away. You can review them later in the notification center (Win + N).",
    "guide.winNotifyPriorityLead":
      "If you play Hisoutensoku in fullscreen, we strongly recommend adding asobby to priority notifications so important alerts are more likely during Focus assist / Do not disturb.",
    "guide.winNotifyWin11Title": "Windows 11 — Set priority notifications",
    "guide.winNotifyWin11Step1":
      "Open Settings → System → Notifications → Set priority notifications.",
    "guide.winNotifyWin11Step2":
      "Under Apps, click Add apps and choose asobby from the list (it may appear after the first notification).",
    "guide.winNotifyWin11Step3":
      "Confirm notifications for asobby are enabled on the same page.",
    "guide.winNotifyScreenshotAlt":
      "Windows 11 priority notifications settings. Use Add apps to register asobby.",
    "guide.winNotifyScreenshotCaption":
      "Windows 11 — System → Notifications → Set priority notifications",
    "guide.winNotifyImportant":
      "Only host connection failures (e.g. port not open) use Important priority on the asobby side. Other notifications use the default style.",
    "guide.winNotifyWin10":
      "On Windows 10, open Settings → System → Notifications → Focus assist and turn off rules that auto-enable during games or fullscreen apps, and allow notifications from asobby.",
    "guide.sectionAv": "Antivirus warnings",
    "guide.avIntro":
      "The asobby client (PyInstaller one-file exe) is unsigned, so Windows Defender may flag false positives. asobby does not contain malware.",
    "guide.avOpenSource":
      "Source code is public at https://github.com/stanak/asobby . Compare with Actions build logs or build it yourself if unsure.",
    "guide.avAllowTitle": "Allow in Windows Defender",
    "guide.avAllowStep1":
      "Open Virus & threat protection → Protection history and select the asobby detection.",
    "guide.avAllowStep2":
      "Choose Actions → Allow on device.",
    "guide.avAllowStep3":
      "Download asobby.exe again from GitHub Releases and run it.",
    "guide.avReport":
      "Report a false positive to Microsoft at https://www.microsoft.com/en-us/wdsi/filesubmission ; whitelisting may improve after definition updates.",
    "guide.sectionNotify": "Common notifications",
    "guide.notifyLangLead":
      "Toast text follows the language selected under Language / 言語 in the tray menu (Japanese or English). This is separate from the web lobby language on asobby.com.",
    "guide.notifyPostFailed":
      "Post failed — the server could not verify your host. Check port forwarding, Autopunch, and firewall.",
    "guide.notifyLogin":
      "Login required — sign in with Discord before auto-posting and other features.",
    "guide.notifyCasual":
      "Casual match — even on ranked posts, stats stay casual if the opponent is not logged in or ranks do not match.",
    "guide.notifyUpdate":
      "Update available — a new exe is published; download it from the tray menu.",
    "guide.notifyHighPing":
      "High ping warning — toast on your PC when the connected guest’s ping is at or above your threshold (e.g. “High ping from Alice: 80ms (warn threshold: 60ms+)”).",
    "guide.notifySessionScore":
      "Win-loss count — during a streak vs. the same opponent, shows host-client score (e.g. “Win-loss count 2-1 (host-client)”).",
    "guide.notifyRequest":
      "Requests — Giuroll requests or casual invites from lobby viewers. Interactive toasts let you accept or decline.",
    "guide.notifySync":
      "Stats sync — start, success, or failure of manual sync (e.g. “Stats synced (pulled 3 / pushed 1)”).",
    "guide.notifySessionExpired":
      "Session expired — when your Discord login expires; prompts you to sign in again.",
    "guide.notifyDiscordLogin":
      "Discord login — success, timeout, or failure.",
    "guide.notifyReplayRefusal":
      "Replay saving refusal — when you start or clear replay saving refusal.",
    "guide.notifyMemoryAccess":
      "Memory not readable — Hisoutensoku was detected but match data cannot be read (e.g. game running as administrator).",
  };

  // Player profiles and search.
  ja["players.mainCharacter"] = "メインキャラクター";
  en["players.mainCharacter"] = "Main character";
  Object.assign(ja, {
    "nav.players": "プレイヤー検索",
    "nav.profile": "プロフィール編集",
    "players.title": "プレイヤーを探す",
    "players.analyticsTitle": "プレイヤー統計",
    "players.analyticsIntro": "条件を組み合わせて、プレイヤーの分布や集団の戦績を比較できます。グラフの項目からも絞り込めます。",
    "players.all": "すべて",
    "players.ageBand": "年齢層",
    "players.ageUnder10": "10歳未満",
    "players.ageDecade": "{n}代",
    "players.age100": "100歳以上",
    "players.ageUnknown": "秘密・未登録",
    "players.playedCharacter": "使用キャラ（確定戦績）",
    "players.matchType": "対戦種別",
    "players.allMatches": "すべての対戦",
    "players.rankedMatches": "ランクマッチ",
    "players.casualMatches": "カジュアル",
    "players.applyFilters": "集計する",
    "players.analyticsFilterHint": "条件はANDで組み合わせます。使用キャラ・対戦種別を指定すると、その確定戦績がある人だけが分布の対象になります。個人の勝率公開設定によらず集計します。",
    "players.analyticsPrivacy": "年齢は公開・統計利用を許可した情報のみ使用します。5人未満の集計は非表示。合計からの逆算を避けるため別の区分や戦績合計も伏せる場合があります。個人名・生年月日は表示しません。",
    "players.analyticsHidden": "集計を表示できません",
    "players.analyticsHiddenHint": "対象が{n}人未満、または該当者がいないため、人数・分布・戦績を非表示にしています。条件を減らしてください。",
    "players.analyticsSummary": "選択した条件の集計",
    "players.cohortPlayers": "対象プレイヤー",
    "players.matchPlayers": "対象戦績のある人",
    "players.uniqueMatches": "対戦数（重複なし）",
    "players.participations": "延べ対戦数（各プレイヤー視点）",
    "players.analyticsAsOf": "{date}（日本時間）の年齢・現在のランクとプロフィールで集計。ランクは初期値のままの人も含みます。",
    "players.participationHint": "条件内の2人が対戦した場合、対戦数は1・延べ対戦数は2です。勝率は勝利数÷延べ対戦数（引き分けを含む）で、個人勝率の単純平均ではありません。",
    "players.ageDistribution": "年齢層の分布",
    "players.rankDistribution": "ランク分布",
    "players.countryDistribution": "居住国・地域の分布",
    "players.deviceDistribution": "入力デバイスの分布",
    "players.characterStatistics": "キャラ別対戦数・勝率",
    "players.characterStatisticsHint": "個人の勝率が非公開の人も含め、確定戦績を集団で集計します。各キャラの対象者が{n}人未満なら非表示。ランダムはDBに20として残る戦績のみで、メインキャラの登録とは別です。",
    "players.suppressed": "非表示",
    "players.intro": "好きなゲームやキャラクターから、天則仲間を見つけよう。",
    "players.profile": "プレイヤープロフィール",
    "players.edit": "プロフィールを編集",
    "players.editHint": "登録は任意です。生年月日・年齢・勝率はそれぞれの公開設定に従います。それ以外の入力内容はログインユーザーに公開されます。",
    "players.name": "プレイヤーネーム",
    "players.bio": "自己紹介",
    "players.bioHint": "最大400文字。改行・絵文字を使用できます。HTMLやMarkdownは装飾されず、そのまま表示します。ログインユーザーに公開されます。",
    "players.bioCount": "{n} / 400文字",
    "players.bioTooLong": "自己紹介は400文字以内で入力してください。",
    "players.links": "SNS・Webサイト",
    "players.linksHint": "ラベルとURLの組を最大10件登録できます。ラベルは40文字、URLは2048文字まで。YouTube・Twitch・X・個人サイトなどに使えます。ログインユーザーに公開されます。",
    "players.addLink": "リンクを追加",
    "players.removeLink": "このリンクを削除",
    "players.linkLabel": "ラベル",
    "players.linkLabelExample": "YouTube / Twitch / X / 個人サイト",
    "players.linkLabelError": "ラベルを1〜40文字で入力してください。制御文字は使用できません。",
    "players.linkUrlError": "http:// または https:// で始まる、認証情報や空白を含まないURLを入力してください。",
    "players.linkInvalid": "リンクのラベルとURLを確認してください。",
    "players.externalLinksHint": "ユーザーが登録した外部リンクです。新しいタブで開きます。",
    "players.nameHint": "天則と同じCP932で24バイトまで（日本語12文字・半角英数字24文字相当）。空欄でも登録できます。",
    "players.lobbyName": "ロビーではDiscord表示名の代わりにプレイヤーネームを使う",
    "players.discord": "Discord表示名 / ユーザー名",
    "players.birth": "生年月日",
    "players.secret": "秘密（保存しない）",
    "players.birthVisibility": "生年月日の公開範囲",
    "players.birthPublic": "公開・検索可能（年齢のみ公開）",
    "players.birthStatistics": "非公開（統計利用を許可）",
    "players.privateAge": "非公開",
    "players.birthHint": "生年月日そのものは他のユーザーに表示しません。「公開・検索可能」は年齢を表示し、年齢検索と全ユーザー統計に使用します。「非公開」は統計だけに使用し、表示・年齢検索の対象外です。「秘密」は保存せず、保存済みの生年月日も削除します。",
    "players.age": "年齢",
    "players.ageValue": "{n}歳",
    "players.ageMin": "年齢：下限",
    "players.ageMax": "年齢：上限",
    "players.country": "居住国・地域",
    "players.countryHint": "自己申告の情報です。検索や全ユーザー統計に使用します。ロビーの接続先IPの国旗とは別の情報です。",
    "players.device": "入力デバイス",
    "players.deviceModel": "型番（任意）",
    "players.deviceSearch": "型番・モデル名",
    "players.keyboard": "キーボード",
    "players.gamepad": "ゲームパッド",
    "players.arcade": "アーケードコントローラ",
    "players.other": "その他",
    "players.favorites": "推しプレイヤー",
    "players.favoriteHint": "1人ずつ入力して追加できます（最大20人）。名前のリンクからプレイヤーネーム・Discord名を部分一致検索できます。",
    "players.favoriteSearch": "推しプレイヤー名を含むプロフィール",
    "players.games": "天則以外の好きなゲーム",
    "players.gamesHint": "検索できるので正式名称での入力がおすすめです。1タイトルずつ追加できます（最大30件）。",
    "players.add": "追加",
    "players.remove": "削除：{name}",
    "players.rank": "ランク",
    "players.rating": "Phレート",
    "players.strong": "得意キャラ",
    "players.weak": "苦手キャラ",
    "players.charHint": "得意・苦手それぞれ20キャラから複数選択できます。未選択でも登録できます。検索ではそれぞれ1キャラを指定します。",
    "players.searchHint": "文字は部分一致（英字の大小を区別しません）。条件間はAND、ランクは選択したいずれかで検索します。Phレート・対戦数・対戦相手数・勝率では検索できません。",
    "players.searchName": "プレイヤーネーム / Discord名",
    "players.filters": "検索条件",
    "players.search": "検索",
    "players.reset": "条件をクリア",
    "players.results": "{n}人のプレイヤー",
    "players.noResults": "条件に一致するプレイヤーはいません。",
    "players.previous": "前へ",
    "players.next": "次へ",
    "players.page": "{n}ページ",
    "players.basics": "基本情報",
    "players.interests": "デバイスと好きなもの",
    "players.characters": "キャラクター",
    "players.privacy": "戦績の公開設定",
    "players.allowWinrates": "個人ページのキャラ別勝率を他のユーザーにも公開する",
    "players.privacyHint": "初期状態は非公開です。非公開でも本人には表示されます。非公開の戦績も、個人を表示しないプレイヤー統計には使用します（5人未満の集計は非表示）。ランク・総対戦数・対戦相手数はDBの確定戦績から表示され、編集できません。",
    "players.save": "保存する",
    "players.saved": "保存しました。ロビーの表示にも反映しました。",
    "players.saving": "保存中…",
    "players.view": "自分のページを見る",
    "players.unset": "未登録",
    "players.notFound": "このプレイヤーは見つかりません。",
    "players.total": "総対戦数",
    "players.opponents": "対戦相手数（重複なし）",
    "players.countHint": "確定済みのDB戦績を集計しています。対戦相手数はアカウントIDで重複を除外します。相手未同定の{n}戦は人数に含めていません。",
    "players.winrates": "自キャラ別勝率",
    "players.privateRates": "キャラ別勝率は非公開です。",
    "players.ownRates": "本人にだけ表示しています（現在は非公開）。",
    "players.rateHint": "勝率＝勝利数 ÷ 対戦数。引き分けも対戦数に含みます。",
    "players.char": "キャラ",
    "players.matches": "対戦数",
    "players.wins": "勝",
    "players.losses": "敗",
    "players.draws": "分",
    "players.rate": "勝率",
    "players.login": "Discordでログイン",
    "players.loginHint": "プロフィールの閲覧・検索・編集にはDiscordログインが必要です。",
    "players.rangeError": "下限は上限以下にしてください。",
    "players.tagLimit": "これ以上追加できません。",
    "players.stats": "全ユーザー統計",
    "players.statsHint": "年齢は公開・統計利用許可のある情報を集計します。秘密の生年月日・未登録の国は、それぞれの集計から除外します。",
    "players.registered": "登録済み {n}人",
  });
  Object.assign(en, {
    "nav.players": "Players",
    "nav.profile": "Edit profile",
    "players.title": "Find players",
    "players.analyticsTitle": "Player statistics",
    "players.analyticsIntro": "Combine filters to explore player distributions and aggregate match results. Chart labels also apply filters.",
    "players.all": "All",
    "players.ageBand": "Age group",
    "players.ageUnder10": "Under 10",
    "players.ageDecade": "{n}s",
    "players.age100": "100+",
    "players.ageUnknown": "Secret / not provided",
    "players.playedCharacter": "Played character (confirmed results)",
    "players.matchType": "Match type",
    "players.allMatches": "All matches",
    "players.rankedMatches": "Ranked",
    "players.casualMatches": "Casual",
    "players.applyFilters": "Apply filters",
    "players.analyticsFilterHint": "Filters combine with AND. Selecting a character or match type limits the population to players with matching confirmed results, regardless of individual win-rate visibility.",
    "players.analyticsPrivacy": "Age uses public or statistically consented dates only. Groups below 5 players are hidden. Other buckets or match totals may also be hidden to prevent subtraction. Names and birth dates are never returned.",
    "players.analyticsHidden": "Statistics unavailable",
    "players.analyticsHiddenHint": "This selection has fewer than {n} players, or no matches. Counts, distributions and results are hidden. Try fewer filters.",
    "players.analyticsSummary": "Selected population",
    "players.cohortPlayers": "Players",
    "players.matchPlayers": "Players with matching results",
    "players.uniqueMatches": "Distinct matches",
    "players.participations": "Player participations",
    "players.analyticsAsOf": "Age as of {date} (Japan time); ranks and profiles are current, not historical. Ranks include unchanged defaults.",
    "players.participationHint": "A match between two selected players counts as 1 match and 2 participations. Win rate is wins / participations including draws, not an average of individual rates.",
    "players.ageDistribution": "Age distribution",
    "players.rankDistribution": "Rank distribution",
    "players.countryDistribution": "Country / region distribution",
    "players.deviceDistribution": "Input device distribution",
    "players.characterStatistics": "Matches & win rates by character",
    "players.characterStatisticsHint": "Confirmed results include players with private win rates. Characters with fewer than {n} players are hidden. Random covers stored character ID 20, independently of the main character on profiles.",
    "players.suppressed": "Hidden",
    "players.intro": "Find fellow Hisoutensoku players by games, characters, and interests.",
    "players.profile": "Player profile",
    "players.edit": "Edit your profile",
    "players.editHint": "All fields are optional. Birth date, age, and win rates follow their privacy settings. Other entered information is visible to signed-in users.",
    "players.name": "Player name",
    "players.bio": "Bio",
    "players.bioHint": "Up to 400 characters, including line breaks and emoji. HTML and Markdown are displayed as plain text. Visible to signed-in users.",
    "players.bioCount": "{n} / 400 characters",
    "players.bioTooLong": "Keep your bio within 400 characters.",
    "players.links": "Social links & websites",
    "players.linksHint": "Add up to 10 label/URL pairs for YouTube, Twitch, X, your website, or other pages. Labels: 40 characters; URLs: 2048 characters. Visible to signed-in users.",
    "players.addLink": "Add link",
    "players.removeLink": "Remove this link",
    "players.linkLabel": "Label",
    "players.linkLabelExample": "YouTube / Twitch / X / My website",
    "players.linkLabelError": "Enter a label of 1–40 characters, without control characters.",
    "players.linkUrlError": "Enter an http:// or https:// URL without credentials or whitespace.",
    "players.linkInvalid": "Check the link labels and URLs.",
    "players.externalLinksHint": "External links provided by this user. Open in a new tab.",
    "players.nameHint": "Up to 24 CP932 bytes, as in Hisoutensoku (12 full-width Japanese or 24 ASCII characters). May be left blank.",
    "players.lobbyName": "Use my player name instead of my Discord display name in the lobby",
    "players.discord": "Discord display name / username",
    "players.birth": "Birth date",
    "players.secret": "Secret (not stored)",
    "players.birthVisibility": "Birth date privacy",
    "players.birthPublic": "Public and searchable (age only)",
    "players.birthStatistics": "Private (allow statistical use)",
    "players.privateAge": "Private",
    "players.birthHint": "Your actual birth date is never shown to others. Public shows your age and enables age searches and population statistics. Private uses it only for statistics, not display or age searches. Secret does not store it and deletes any previously saved birth date.",
    "players.age": "Age",
    "players.ageValue": "Age {n}",
    "players.ageMin": "Minimum age",
    "players.ageMax": "Maximum age",
    "players.country": "Country / region of residence",
    "players.countryHint": "Self-reported; used in searches and population statistics. Separate from the lobby's IP-based flags.",
    "players.device": "Input device",
    "players.deviceModel": "Model (optional)",
    "players.deviceSearch": "Device model",
    "players.keyboard": "Keyboard",
    "players.gamepad": "Gamepad",
    "players.arcade": "Arcade controller",
    "players.other": "Other",
    "players.favorites": "Favourite players",
    "players.favoriteHint": "Add names one at a time (up to 20). Their links search player names and Discord names by partial match.",
    "players.favoriteSearch": "Profiles mentioning a favourite player",
    "players.games": "Favourite games besides Hisoutensoku",
    "players.gamesHint": "Use official titles to make searching easier. Add up to 30 titles, one at a time.",
    "players.add": "Add",
    "players.remove": "Remove {name}",
    "players.rank": "Rank",
    "players.rating": "Ph rating",
    "players.strong": "Strong characters",
    "players.weak": "Difficult characters",
    "players.charHint": "Select any of the 20 characters for each field, or leave them empty. Search filters still take one character per field.",
    "players.searchHint": "Text uses case-insensitive partial matching. Conditions combine with AND; ranks match any selection. Ph rating, match counts, opponent counts, and win rates are not searchable.",
    "players.searchName": "Player name / Discord name",
    "players.filters": "Search filters",
    "players.search": "Search",
    "players.reset": "Clear filters",
    "players.results": "{n} players",
    "players.noResults": "No players match these filters.",
    "players.previous": "Previous",
    "players.next": "Next",
    "players.page": "Page {n}",
    "players.basics": "About you",
    "players.interests": "Devices & interests",
    "players.characters": "Characters",
    "players.privacy": "Statistics privacy",
    "players.allowWinrates": "Show my individual character win rates to other users",
    "players.privacyHint": "Private by default; you can always see your own rates. Private results still contribute to aggregate player statistics without individual identities (groups below 5 players are hidden). Rank, total matches, and distinct opponents come from confirmed database records and cannot be edited here.",
    "players.save": "Save profile",
    "players.saved": "Saved. Your lobby display is updated too.",
    "players.saving": "Saving…",
    "players.view": "View my page",
    "players.unset": "Not set",
    "players.notFound": "Player not found.",
    "players.total": "Total matches",
    "players.opponents": "Distinct opponents",
    "players.countHint": "Based on confirmed database records. Opponents are deduplicated by account ID; {n} matches with unidentified opponents are excluded from the opponent count.",
    "players.winrates": "Win rates by your character",
    "players.privateRates": "Character win rates are private.",
    "players.ownRates": "Only you can see these rates (currently private).",
    "players.rateHint": "Win rate = wins / matches, including draws in the denominator.",
    "players.char": "Character",
    "players.matches": "Matches",
    "players.wins": "Wins",
    "players.losses": "Losses",
    "players.draws": "Draws",
    "players.rate": "Win rate",
    "players.login": "Log in with Discord",
    "players.loginHint": "Log in with Discord to browse, search, or edit profiles.",
    "players.rangeError": "Minimum must not exceed maximum.",
    "players.tagLimit": "No more items can be added.",
    "players.stats": "Player demographics",
    "players.statsHint": "Age statistics include Public and Private (statistical use) dates, but not Secret dates. Unset countries are excluded from country statistics.",
    "players.registered": "{n} provided",
  });

  const dicts = { ja, en };

  /** @param {string} key @param {Record<string, string|number>|undefined} params */
  function t(key, params) {
    let s = dicts[lang][key];
    if (s == null) s = dicts.ja[key] || key;
    if (params) {
      for (const [k, v] of Object.entries(params)) {
        s = s.replaceAll(`{${k}}`, String(v));
      }
    }
    return s;
  }

  function getLang() {
    return lang;
  }

  function setLang(next) {
    if (!isLang(next)) return;
    localStorage.setItem(STORAGE_KEY, next);
    const params = new URLSearchParams(location.search);
    params.delete("lang");
    const qs = params.toString();
    location.href = location.pathname + (qs ? `?${qs}` : "");
  }

  function applyDocumentI18n() {
    document.documentElement.lang = lang;
    // Keep the script-free policy page in the reader's selected language.
    for (const link of document.querySelectorAll('a[data-i18n="nav.privacy"]')) {
      link.href = `/privacy?lang=${lang}`;
    }
    for (const link of document.querySelectorAll('a[data-privacy-contact]')) {
      link.href = `/privacy?lang=${lang}#contact`;
    }
    for (const el of document.querySelectorAll("[data-i18n]")) {
      const key = el.getAttribute("data-i18n");
      if (key) el.textContent = t(key);
    }
    for (const el of document.querySelectorAll("[data-i18n-title]")) {
      const key = el.getAttribute("data-i18n-title");
      if (key) el.title = t(key);
    }
    for (const el of document.querySelectorAll("[data-i18n-alt]")) {
      const key = el.getAttribute("data-i18n-alt");
      if (key) el.alt = t(key);
    }
    const titleEl = document.querySelector("title[data-i18n]");
    if (titleEl) {
      const key = titleEl.getAttribute("data-i18n");
      if (key) document.title = t(key);
    }
  }

  function initLangToggle() {
    const btn = document.getElementById("lang-toggle");
    if (!btn) return;
    function updateLabel() {
      btn.textContent = LANG_SWITCH_LABEL[lang];
    }
    updateLabel();
    btn.addEventListener("click", () => {
      setLang(lang === "ja" ? "en" : "ja");
    });
  }

  const PRESENCE_HEARTBEAT_MS = 45000;
  const PRESENCE_COUNT_MS = 30000;

  /** @param {number} n */
  function renderOnlineCount(n) {
    const el = document.getElementById("online-count");
    if (!el) return;
    el.textContent = t("common.onlineCount", { n });
    el.title = t("common.onlineCountTitle");
    el.hidden = false;
  }

  async function sendPresenceHeartbeat() {
    try {
      const res = await fetch("/presence/heartbeat", {
        method: "POST",
        credentials: "same-origin",
      });
      if (!res.ok) return;
      const data = await res.json();
      if (data.ok && typeof data.count === "number") {
        renderOnlineCount(data.count);
      }
    } catch (_) {}
  }

  async function refreshOnlineCount() {
    try {
      const res = await fetch("/presence/count");
      if (!res.ok) return;
      const data = await res.json();
      if (data.ok && typeof data.count === "number") {
        renderOnlineCount(data.count);
      }
    } catch (_) {}
  }

  function initOnlinePresence() {
    if (!document.getElementById("online-count")) return;
    sendPresenceHeartbeat();
    refreshOnlineCount();
    window.setInterval(sendPresenceHeartbeat, PRESENCE_HEARTBEAT_MS);
    window.setInterval(refreshOnlineCount, PRESENCE_COUNT_MS);
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") {
        sendPresenceHeartbeat();
        refreshOnlineCount();
      }
    });
  }

  const ERROR_MAP = {
    "invalid or expired session": "err.invalidSession",
    "login required": "err.loginRequired",
    "discord login required": "err.discordLoginRequired",
    "discord login is not configured": "err.discordNotConfigured",
    "database is not configured": "err.databaseNotConfigured",
    "post not found": "err.postNotFound",
    "invalid owner_token": "err.invalidOwnerToken",
    "not found": "err.notFound",
    "login request expired": "err.loginRequestExpired",
    "invalid port": "err.invalidPort",
    "code expired": "err.codeExpired",
    "user not found": "err.userNotFound",
    "rank already locked": "err.rankAlreadyLocked",
    "rank change already used": "err.rankChangeUsed",
    "ph rank cannot be changed manually": "err.rankChangePh",
    "choose initial rank first": "err.rankChooseFirst",
    "rank is unchanged": "err.rankUnchanged",
    "rank change unavailable": "err.rankChangeUnavailable",
    "stream_url must be youtube, twitch, or niconico": "err.invalidStreamUrl",
    "too many create requests": "err.tooManyCreateRequests",
    "too many active posts": "err.tooManyActivePosts",
    "cannot message your own post": "err.cannotMessageOwnPost",
    "giuroll is already enabled": "err.giurollAlreadyEnabled",
    "not a ranked post": "err.notRankedPost",
    "please wait before sending another message": "err.messageCooldown",
    "message not found": "err.messageNotFound",
    "already replied": "err.alreadyReplied",
    "empty body": "err.emptyBody",
    "replay too large": "err.replayTooLarge",
    "this client version is no longer supported; please update asobby":
      "err.clientOutdated",
    "too many rows in tsk database": "err.tooManyTskRows",
    "tsk database too large": "err.tskDatabaseTooLarge",
    "not a sqlite database": "err.notSqliteDatabase",
    "addr must be IPv4:port (IPv6 is not supported by the game)":
      "err.addrMustBeIpv4",
    "host not reachable": "err.hostNotReachable",
    "autopunch host not reachable (is autopunch running?)":
      "err.autopunchHostNotReachable",
  };

  /** @param {unknown} detail */
  function tError(detail) {
    if (detail == null || detail === "") return t("err.unknown");
    if (typeof detail === "object") {
      const obj = /** @type {{ message?: string; detail?: string }} */ (detail);
      if (obj.message) return tError(obj.message);
      if (obj.detail) return tError(obj.detail);
      return t("err.unknown");
    }
    const s = String(detail);
    const mapped = ERROR_MAP[s];
    if (mapped) return t(mapped);
    const tskPrefix = "invalid tsk database:";
    if (s.startsWith(tskPrefix)) {
      return t("err.invalidTskDatabase", {
        reason: s.slice(tskPrefix.length).trim(),
      });
    }
    return s;
  }

  window.t = t;
  window.getLang = getLang;
  window.setLang = setLang;
  window.applyDocumentI18n = applyDocumentI18n;
  window.initLangToggle = initLangToggle;
  window.initOnlinePresence = initOnlinePresence;
  window.tError = tError;
})();
