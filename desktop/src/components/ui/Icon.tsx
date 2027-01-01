/**
 * [INPUT] 无项目内依赖
 * [OUTPUT]
 * - Icon / IconName: 图标与图标名
 * [POS] 图标。界面用到的全部图标。
 */

const PATHS = {
  plus: 'M8 3v10M3 8h10',
  x: 'M4 4l8 8M12 4l-8 8',
  folder:
    'M2 4.5A1.5 1.5 0 0 1 3.5 3H6l1.5 1.5h5A1.5 1.5 0 0 1 14 6v5.5a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 2 11.5z',
  refresh: 'M13 8a5 5 0 1 1-1.5-3.5M13 3v3h-3',
  check: 'M3 8.5l3.2 3L13 5',
  alert: 'M8 2.5l6 10.5H2zM8 7v3M8 11.6v.01',
  rotate: 'M3 7a5 5 0 0 1 8.7-2.5M13 3v3h-3M13 9a5 5 0 0 1-8.7 2.5M3 13v-3h3',
  chevron: 'M6 3.5L10.5 8 6 12.5',
  panelLeft: 'M2.5 3.5h11a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1zM6.5 3.5v9',
  panelRight: 'M2.5 3.5h11a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1zM9.5 3.5v9',
  external: 'M9 3h4v4M13 3L7.5 8.5M12 9.5V12a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h2.5',
  copy: 'M5.5 5.5h6a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1h-6a1 1 0 0 1-1-1v-6a1 1 0 0 1 1-1zM3.5 10.5v-7a1 1 0 0 1 1-1h6',
  trash: 'M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.5 8.5h6l.5-8.5',
  user: 'M8 8a2.6 2.6 0 1 0 0-5.2 2.6 2.6 0 0 0 0 5.2zM3 13.5c.5-2.5 2.5-3.5 5-3.5s4.5 1 5 3.5',
  chart: 'M3.5 13V8.5M8 13V3M12.5 13V6',
  terminal: 'M2.5 3.5h11a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1zM4.5 6.5l2 1.5-2 1.5M8 10h3',
  spark: 'M8 2l1.5 4.5L14 8l-4.5 1.5L8 14l-1.5-4.5L2 8l4.5-1.5z',
  card: 'M2.5 4h11a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1zM1.5 6.5h13M4 9.5h3',
  edit: 'M10.5 3l2.5 2.5M3 13l.7-2.8 7.8-7.8a1 1 0 0 1 1.4 0l.7.7a1 1 0 0 1 0 1.4l-7.8 7.8z',
  search: 'M7 11.5a4.5 4.5 0 1 1 0-9 4.5 4.5 0 0 1 0 9zM10.4 10.4L13.5 13.5',
  arrowDown: 'M8 3v10M4 9.5L8 13.5l4-4',
  sun: 'M8 5.2a2.8 2.8 0 1 0 0 5.6 2.8 2.8 0 0 0 0-5.6zM8 1.5v1.3M8 13.2v1.3M1.5 8h1.3M13.2 8h1.3M3.4 3.4l.9.9M11.7 11.7l.9.9M12.6 3.4l-.9.9M4.3 11.7l-.9.9',
  moon: 'M12.8 9.8A5.2 5.2 0 0 1 6.2 3.2 5.2 5.2 0 1 0 12.8 9.8z',
  info: 'M8 1.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM8 7.5v3.5M8 5.2v.01',
  globe:
    'M8 1.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM1.7 8h12.6M8 1.5c1.8 1.8 2.8 4.1 2.8 6.5S9.8 12.7 8 14.5C6.2 12.7 5.2 10.4 5.2 8S6.2 3.3 8 1.5z',
} as const;

export type IconName = keyof typeof PATHS;

interface IconProps {
  name: IconName;
  size?: number;
  spin?: boolean;
}

export function Icon({ name, size = 16, spin = false }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={spin ? 'spin' : undefined}
      aria-hidden="true"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}
