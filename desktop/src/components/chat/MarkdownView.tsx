/**
 * [INPUT]
 * - bridge::getBridge (POS: 外链打开)
 * - components/ui/Icon::Icon (POS: 图标)
 * - state/ui::useUi (POS: 界面提示)
 * - marked::marked (POS: AST 解析，绝不使用 innerHTML)
 * [OUTPUT]
 * - MarkdownView: 零 XSS 的 React AST Markdown 渲染器与代码块一键复制
 * [POS] Markdown 渲染器。使用 marked.lexer 解析 AST 并安全渲染标题、列表、表格、链接与可复制代码块。
 */

import { memo, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { marked, type Token, type Tokens } from 'marked';
import { getBridge } from '../../bridge';
import { useUi } from '../../state/ui';
import { Icon } from '../ui/Icon';

function isSafeHref(href: string): boolean {
  try {
    const url = new URL(href);
    return url.protocol === 'https:' || url.protocol === 'http:' || url.protocol === 'mailto:';
  } catch {
    return false;
  }
}

function CodeBlock({ lang, code }: { lang: string; code: string }) {
  const [copied, setCopied] = useState(false);
  const notify = useUi((state) => state.notify);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (timerRef.current !== null) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };
  }, []);

  const handleCopy = () => {
    void navigator.clipboard
      .writeText(code)
      .then(() => {
        if (!mountedRef.current) return;
        setCopied(true);
        if (timerRef.current !== null) clearTimeout(timerRef.current);
        timerRef.current = setTimeout(() => {
          timerRef.current = null;
          if (mountedRef.current) setCopied(false);
        }, 1500);
      })
      .catch(() => {
        if (mountedRef.current) notify('未能复制代码，请检查剪贴板权限', 'error');
      });
  };

  return (
    <div className="md-codeblock">
      <div className="md-codeblock__bar">
        <span className="md-codeblock__lang">{lang || 'text'}</span>
        <button
          type="button"
          className="md-codeblock__copy"
          aria-label="复制代码"
          onClick={handleCopy}
        >
          <Icon name={copied ? 'check' : 'copy'} size={12} />
          <span>{copied ? '已复制' : '复制'}</span>
        </button>
      </div>
      <pre className="md-codeblock__pre">
        <code>{code}</code>
      </pre>
    </div>
  );
}

function renderInline(tokens: Token[], keyPrefix: string): ReactNode[] {
  return tokens.map((token, idx) => {
    const key = `${keyPrefix}-${String(idx)}`;
    switch (token.type) {
      case 'text': {
        const t = token as Tokens.Text;
        return t.tokens ? <span key={key}>{renderInline(t.tokens, key)}</span> : t.text;
      }
      case 'escape':
        return (token as Tokens.Escape).text;
      case 'strong':
        return <strong key={key}>{renderInline((token as Tokens.Strong).tokens, key)}</strong>;
      case 'em':
        return <em key={key}>{renderInline((token as Tokens.Em).tokens, key)}</em>;
      case 'del':
        return <del key={key}>{renderInline((token as Tokens.Del).tokens, key)}</del>;
      case 'codespan':
        return (
          <code key={key} className="md-inline-code">
            {(token as Tokens.Codespan).text}
          </code>
        );
      case 'br':
        return <br key={key} />;
      case 'link': {
        const link = token as Tokens.Link;
        if (!isSafeHref(link.href)) {
          return <span key={key}>{renderInline(link.tokens, key)}</span>;
        }
        return (
          <a
            key={key}
            href={link.href}
            title={link.title ?? link.href}
            className="md-link"
            onClick={(e) => {
              e.preventDefault();
              void getBridge()
                .openUrl(link.href)
                .catch(() => { useUi.getState().notify('没能打开链接', 'error'); });
            }}
          >
            {renderInline(link.tokens, key)}
          </a>
        );
      }
      case 'image': {
        const img = token as Tokens.Image;
        return (
          <span key={key} className="md-inline-code">
            [{img.text || img.href}]
          </span>
        );
      }
      default:
        return <span key={key}>{token.raw}</span>;
    }
  });
}

function renderHeading(token: Tokens.Heading, key: string): ReactNode {
  const children = renderInline(token.tokens, key);
  switch (token.depth) {
    case 1:
      return <h1 key={key}>{children}</h1>;
    case 2:
      return <h2 key={key}>{children}</h2>;
    case 3:
      return <h3 key={key}>{children}</h3>;
    case 4:
      return <h4 key={key}>{children}</h4>;
    case 5:
      return <h5 key={key}>{children}</h5>;
    default:
      return <h6 key={key}>{children}</h6>;
  }
}

function renderBlocks(tokens: Token[], keyPrefix = 'b'): ReactNode[] {
  return tokens.map((token, idx) => {
    const key = `${keyPrefix}-${String(idx)}`;
    switch (token.type) {
      case 'space':
        return null;
      case 'heading':
        return renderHeading(token as Tokens.Heading, key);
      case 'paragraph':
        return <p key={key}>{renderInline((token as Tokens.Paragraph).tokens, key)}</p>;
      case 'text': {
        const t = token as Tokens.Text;
        return <p key={key}>{t.tokens ? renderInline(t.tokens, key) : t.text}</p>;
      }
      case 'code': {
        const c = token as Tokens.Code;
        return <CodeBlock key={key} lang={c.lang ?? ''} code={c.text} />;
      }
      case 'blockquote':
        return (
          <blockquote key={key} className="md-quote">
            {renderBlocks((token as Tokens.Blockquote).tokens, key)}
          </blockquote>
        );
      case 'list': {
        const list = token as Tokens.List;
        const Tag = list.ordered ? 'ol' : 'ul';
        return (
          <Tag
            key={key}
            className="md-list"
            start={list.ordered && typeof list.start === 'number' ? list.start : undefined}
          >
            {list.items.map((item, i) => (
              <li key={`${key}-li-${String(i)}`} className={item.task ? 'md-task-item' : undefined}>
                {item.task && (
                  <input type="checkbox" readOnly checked={Boolean(item.checked)} className="md-checkbox" />
                )}
                <div className="md-list__body">{renderBlocks(item.tokens, `${key}-${String(i)}`)}</div>
              </li>
            ))}
          </Tag>
        );
      }
      case 'table': {
        const tbl = token as Tokens.Table;
        return (
          <div key={key} className="md-table-wrap">
            <table className="md-table">
              <thead>
                <tr>
                  {tbl.header.map((cell, ci) => (
                    <th key={ci} style={{ textAlign: cell.align ?? undefined }}>
                      {renderInline(cell.tokens, `${key}-th-${String(ci)}`)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {tbl.rows.map((row, ri) => (
                  <tr key={ri}>
                    {row.map((cell, ci) => (
                      <td key={ci} style={{ textAlign: cell.align ?? undefined }}>
                        {renderInline(cell.tokens, `${key}-td-${String(ri)}-${String(ci)}`)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      }
      case 'hr':
        return <hr key={key} className="md-hr" />;
      case 'html':
        return (
          <pre key={key} className="md-raw-html">
            {(token as Tokens.HTML).text}
          </pre>
        );
      default:
        return token.raw ? <p key={key}>{token.raw}</p> : null;
    }
  });
}

export const MarkdownView = memo(function MarkdownView({ text }: { text: string }) {
  const tokens = useMemo(() => marked.lexer(text), [text]);
  if (!text) return null;
  return <div className="md-root">{renderBlocks(tokens)}</div>;
});
