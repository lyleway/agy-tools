/**
 * [INPUT]
 * - App::App (POS: 应用根组件)
 * - components/TrayPopover::TrayPopover (POS: 状态栏悬浮卡片)
 * [OUTPUT]
 * - 页面挂载：把 App 渲染进 #root
 * [POS] 前端入口。加载样式并把 App 挂到页面根节点。
 */

import '@xterm/xterm/css/xterm.css';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { TrayPopover } from './components/TrayPopover';
import './styles/tokens.css';
import './styles/base.css';
import './styles/ui.css';
import './styles/sidebar.css';
import './styles/account-rows.css';
import './styles/stage.css';
import './styles/context.css';
import './styles/dialog.css';
import './styles/dialogs.css';
import './styles/about.css';
import './styles/setting-bar.css';
import './styles/proxy.css';
import './styles/release-notes.css';
import './styles/usage.css';
import './styles/usage-cards.css';
import './styles/usage-accounts.css';
import './styles/usage-quota.css';
import './styles/accounts.css';
import './styles/account-subscription.css';
import './styles/terminal.css';
import './styles/tray.css';

const root = document.getElementById('root');
if (!root) throw new Error('The page has no root element');
const view = new URLSearchParams(window.location.search).get('view');
if (view === 'tray') document.documentElement.classList.add('is-tray');
createRoot(root).render(view === 'tray' ? <TrayPopover /> : <App />);
