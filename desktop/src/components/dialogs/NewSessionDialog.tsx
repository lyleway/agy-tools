/**
 * [INPUT]
 * - bridge::getBridge (POS: 后端桥入口)
 * - components/dialogs/AccountChoice::AccountChoice (POS: 账号选择)
 * - components/dialogs/DirectoryField::DirectoryField (POS: 目录选择)
 * - components/dialogs/ModelField::ModelField (POS: 模型选择)
 * - components/dialogs/ProxyBar::ProxyBar (POS: 网络代理配置条)
 * - components/dialogs/ProxyField::ProxyField (POS: 代理选择)
 * - components/dialogs/RecentConversationPicker::RecentConversationPicker (POS: 历史对话选择器)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Dialog::Dialog (POS: 对话框外壳)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/catalog::modelName (POS: 账号模型清单判定)
 * - domain/format::localPart (POS: 文案格式化)
 * - domain/modelChoices::canStartChoice, canStartOn, isOffered, modelChoices, startCandidates (POS:
 *   新会话候选与模型选项)
 * - domain/proxy::parseProxyInput (POS: 网络代理规则)
 * - domain/quota::bestAccount, familyOf (POS: 额度读取与自动选号)
 * - domain/rotation::autoGroup, autoTarget, groupNames (POS: 轮换分组)
 * - domain/session::currentAccount (POS: 会话状态语义)
 * - domain/types::Account, Family (POS: 领域类型)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/commands::startSession (POS: 用户命令)
 * - state/prefs::loadLaunch (POS: 本地偏好)
 * - state/proxy::useProxy (POS: 网络代理设置)
 * - state/sessions::useSessions (POS: 会话状态)
 * - state/ui::errorMessage, SessionPreset, useUi (POS: 界面状态)
 * - state/useNow::useNow (POS: 当前时间钩子)
 * [OUTPUT]
 * - NewSessionDialog: 新建会话对话框
 * [POS] 新建会话对话框。选目录、账号（或某个轮换分组）、模型与只对这个会话生效的可选代理后开始会话
 *       （无账号时先引导配置网络代理并添加账号）；也用于换个账号续接对话，保证所选账号与模型相互兼容后才允许开始，
 *       续接时带上被替换会话的自定义名。
 */

import { useEffect, useState } from 'react';
import { getBridge } from '../../bridge';
import { modelName } from '../../domain/catalog';
import {
  canStartChoice,
  canStartOn,
  isOffered,
  modelChoices,
  startCandidates,
} from '../../domain/modelChoices';
import { parseProxyInput } from '../../domain/proxy';
import { bestAccount, familyOf } from '../../domain/quota';
import { autoGroup, autoTarget, groupNames } from '../../domain/rotation';
import { currentAccount } from '../../domain/session';
import type { Account, Family, RecentConversation } from '../../domain/types';
import { useAccounts } from '../../state/accounts';
import { startSession } from '../../state/commands';
import { loadLaunch } from '../../state/prefs';
import { useProxy } from '../../state/proxy';
import { useSessions } from '../../state/sessions';
import { errorMessage, useUi } from '../../state/ui';
import type { SessionPreset } from '../../state/ui';
import { useNow } from '../../state/useNow';
import { localPart } from '../../domain/format';
import { Button } from '../ui/Button';
import { Dialog } from '../ui/Dialog';
import { Icon } from '../ui/Icon';
import { AccountChoice } from './AccountChoice';
import { DirectoryField } from './DirectoryField';
import { ModelField } from './ModelField';
import { ProxyBar } from './ProxyBar';
import { ProxyField } from './ProxyField';
import { RecentConversationPicker } from './RecentConversationPicker';

/** `~/x` means the home directory; the core wants an absolute path. */
function expandHome(path: string, home: string): string {
  if (path === '~') return home;
  return path.startsWith('~/') ? `${home}${path.slice(1)}` : path;
}

interface StartContext {
  accounts: Account[];
  /** The account or group to start on if it can still be used, e.g. the one chosen last time. */
  wanted: string | undefined;
  model: string;
  /** The model cannot change (a conversation being continued), so the account has to fit it. */
  locked: boolean;
  family: Family | null;
  now: number;
  /** An account that is not offered, e.g. the one a conversation is being moved away from. */
  excluding: string;
}

/**
 * The account (or group) and model the dialog opens with; the model is dropped when the account
 * lacks it. What was chosen last time is kept while it works. An account that no longer does
 * gives way to the best one of those in a group (the others are kept for picking by hand); when
 * no account or group is remembered, the first group that can start comes first, as rotating is
 * what the app is for.
 */
function initialChoice({ accounts, wanted, model, locked, family, now, excluding }: StartContext) {
  const fitting = accounts.filter(
    (account) => account.email !== excluding && canStartOn(account, model, locked),
  );
  const grouped = fitting.filter((account) => account.rotation_group !== null);
  const best = (bestAccount(grouped, family, now, model, accounts) ?? fitting[0])?.email ?? '';
  const rotating = groupNames(accounts)
    .map(autoTarget)
    .find((target) => canStartChoice(accounts, target, model, locked, now));
  const forgotten = wanted !== undefined && !accounts.some((account) => account.email === wanted);
  const account =
    wanted !== undefined && canStartChoice(accounts, wanted, model, locked, now)
      ? wanted
      : ((forgotten ? rotating : undefined) ?? best);
  const offered = isOffered(modelChoices(startCandidates(accounts, account)), model);
  return { account, model: locked || offered ? model : '' };
}

export function NewSessionDialog({ preset, inert }: { preset?: SessionPreset; inert: boolean }) {
  const close = useUi((state) => state.close);
  const openDialog = useUi((state) => state.open);
  const accounts = useAccounts((state) => state.snapshot?.accounts ?? []);
  if (accounts.length === 0) {
    return (
      <Dialog
        title={preset?.resume ? '换个账号继续' : '新建会话'}
        inert={inert}
        onClose={close}
        width={560}
        footer={
          <>
            <Button onClick={close}>取消</Button>
            <Button variant="primary" disabled>
              开始会话
            </Button>
          </>
        }
      >
        <div className="notice">
          <p>还没有可用的账号。先添加一个账号，才能开始会话。</p>
          <Button
            variant="primary"
            icon={<Icon name="plus" />}
            onClick={() => {
              openDialog({ kind: 'add-account' });
            }}
          >
            添加账号
          </Button>
        </div>
        <ProxyBar hint="未开启 TUN 模式时，可先设置网络代理再添加账号" />
      </Dialog>
    );
  }
  return <NewSessionForm accounts={accounts} preset={preset} inert={inert} />;
}

function NewSessionForm({
  accounts,
  preset,
  inert,
}: {
  accounts: Account[];
  preset?: SessionPreset;
  inert: boolean;
}) {
  const close = useUi((state) => state.close);
  const home = useUi((state) => state.home);
  const proxyStatus = useProxy((state) => state.status);
  const notify = useUi((state) => state.notify);
  const resume = preset?.resume;
  const replaced = useSessions((state) =>
    state.sessions.find((session) => session.id === resume?.replaces),
  );
  const now = useNow(60_000);
  const [saved] = useState(loadLaunch);

  const [cwd, setCwd] = useState(preset?.cwd ?? (saved.cwd === '' ? home : saved.cwd));
  const [proxy, setProxy] = useState(() => preset?.proxy ?? '');
  // Offered up front only while there is no network proxy yet: the first one typed is likely the one.
  const [saveAsSetting, setSaveAsSetting] = useState(
    () => resume === undefined && proxyStatus?.mode === 'off',
  );
  const locked = resume !== undefined && resume.unlockModel !== true;
  const [initial] = useState(() => {
    const wanted = preset?.model ?? saved.model;
    return initialChoice({
      accounts,
      wanted: resume ? undefined : saved.account,
      model: wanted,
      locked,
      family: familyOf(wanted),
      now,
      excluding: replaced ? currentAccount(replaced) : '',
    });
  });
  const [account, setAccount] = useState(initial.account);
  const [chosenModel, setChosenModel] = useState(initial.model);
  const [note, setNote] = useState('');
  const [starting, setStarting] = useState(false);
  const [conversations, setConversations] = useState<RecentConversation[]>([]);
  const [mode, setMode] = useState<'new' | 'history'>('new');
  const [pickedConversation, setPickedConversation] = useState<RecentConversation | null>(null);

  useEffect(() => {
    if (resume !== undefined) return;
    let cancelled = false;
    void getBridge()
      .conversations()
      .then((items) => {
        if (!cancelled) setConversations(items);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [resume]);

  const choices = modelChoices(startCandidates(accounts, account));
  // What was chosen stops counting once the accounts no longer offer it (their lists changed).
  const model = locked || chosenModel === '' || isOffered(choices, chosenModel) ? chosenModel : '';
  const family = familyOf(model);

  const lockedName = locked ? (model === '' ? '默认模型' : (modelName(accounts, model) ?? model)) : undefined;

  const selectHistoryMode = (nextMode: 'new' | 'history') => {
    setMode(nextMode);
    if (nextMode === 'history') {
      const target = pickedConversation ?? conversations[0] ?? null;
      setPickedConversation(target);
      if (target && target.cwd !== '') setCwd(target.cwd);
    }
  };

  const selectConversation = (item: RecentConversation) => {
    setPickedConversation(item);
    if (item.cwd !== '') setCwd(item.cwd);
  };

  const chooseAccount = (next: string) => {
    setAccount(next);
    const offeredByNext = modelChoices(startCandidates(accounts, next));
    if (locked || model === '' || isOffered(offeredByNext, model)) {
      setNote('');
      return;
    }
    setChosenModel('');
    // Without a list to go by, the hint under the model field says so instead.
    const nextGroup = autoGroup(next);
    const where = nextGroup === null ? `${localPart(next)} 上` : `分组「${nextGroup}」的账号上`;
    const name = modelName(accounts, model) ?? model;
    setNote(offeredByNext.known === 0 ? '' : `「${name}」在 ${where}不能用，已改用默认模型。`);
  };
  const chooseModel = (next: string) => {
    setChosenModel(next);
    setNote('');
  };
  const startable = canStartChoice(accounts, account, model, locked, now);
  const parsedProxy = parseProxyInput(proxy);
  const proxyError = parsedProxy.ok ? null : parsedProxy.error;
  const resuming = resume !== undefined || (mode === 'history' && pickedConversation !== null);
  const ready =
    cwd.trim() !== '' &&
    parsedProxy.ok &&
    startable &&
    !starting &&
    (mode === 'new' || resume !== undefined || pickedConversation !== null);

  const submit = async () => {
    if (!ready) return;
    setStarting(true);
    const normalizedProxy = parsedProxy.value;
    if (saveAsSetting && normalizedProxy !== '') {
      try {
        await useProxy.getState().apply({ mode: 'manual', url: normalizedProxy });
      } catch (error) {
        notify(errorMessage(error), 'error');
        setStarting(false);
        return;
      }
    }
    try {
      await startSession({
        account,
        model,
        cwd: expandHome(cwd.trim(), home),
        resume: resume?.conversationId ?? (mode === 'history' ? pickedConversation?.conversation_id : undefined),
        ...(normalizedProxy !== '' ? { proxy: normalizedProxy } : {}),
        ...(replaced?.customTitle ? { customTitle: replaced.customTitle } : {}),
      });
      if (resume) useSessions.getState().close(resume.replaces);
      close();
    } catch {
      setStarting(false);
    }
  };

  const group = autoGroup(account);
  const explanation =
    group === null
      ? `这个会话只使用 ${localPart(account)}，额度用完时会停下来提醒你，不会自动换号。`
      : `额度用完时，会在分组「${group}」里自动换到下一个账号，并接着原来的对话继续。`;

  return (
    <Dialog
      title={resume ? '换个账号继续' : '新建会话'}
      inert={inert}
      dismissible={!starting}
      onClose={close}
      width={560}
      footer={
        <>
          <Button onClick={close} disabled={starting}>
            取消
          </Button>
          <Button variant="primary" disabled={!ready} busy={starting} onClick={() => void submit()}>
            {resuming ? '继续对话' : '开始会话'}
          </Button>
        </>
      }
    >
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        {resume === undefined && conversations.length > 0 && (
          <div className="segmented" role="tablist" aria-label="会话方式">
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'new'}
              className={`segmented__item${mode === 'new' ? ' is-active' : ''}`}
              onClick={() => {
                selectHistoryMode('new');
              }}
            >
              新对话
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'history'}
              className={`segmented__item${mode === 'history' ? ' is-active' : ''}`}
              onClick={() => {
                selectHistoryMode('history');
              }}
            >
              继续历史对话
              <span className="segmented__count">{conversations.length}</span>
            </button>
          </div>
        )}
        {resume === undefined && mode === 'history' && (
          <RecentConversationPicker
            conversations={conversations}
            selectedId={pickedConversation?.conversation_id ?? ''}
            now={now}
            onSelect={selectConversation}
          />
        )}
        <DirectoryField value={cwd} onChange={setCwd} locked={resume !== undefined} />
        <div className="field">
          <span className="field__label">账号</span>
          <AccountChoice
            accounts={accounts}
            value={account}
            onChange={chooseAccount}
            family={family}
            model={model}
            modelLocked={locked}
            now={now}
          />
          <span className="field__hint">{explanation}</span>
        </div>
        <ModelField
          accounts={accounts}
          account={account}
          choices={choices}
          value={model}
          family={family}
          note={note}
          lockedName={lockedName}
          now={now}
          onChange={chooseModel}
        />
        <ProxyField
          value={proxy}
          normalizedValue={parsedProxy.ok ? parsedProxy.value : ''}
          error={proxyError}
          saveAsSetting={saveAsSetting}
          recentProxies={saved.recentProxies}
          onChange={setProxy}
          onSaveAsSettingChange={setSaveAsSetting}
        />
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}
