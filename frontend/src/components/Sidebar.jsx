import React from 'react';
import { Moon, PanelLeftClose, PanelLeftOpen, Search, Sun } from 'lucide-react';
import { NAV_GROUPS, SETTINGS_ITEM } from '../navigation';

function NavItem({ item, active, badge, collapsed, onSelect }) {
  const Icon = item.icon;
  return (
    <button
      type="button"
      onClick={() => onSelect(item.id)}
      aria-current={active ? 'page' : undefined}
      aria-label={item.label}
      title={collapsed ? item.label : undefined}
      className="nav-item"
    >
      <Icon aria-hidden="true" />
      {!collapsed && <span className="flex-1 truncate">{item.label}</span>}
      {badge && (
        <span
          className={`nav-badge ${badge.bad ? 'is-bad' : ''}`}
          title={`Vyžaduje pozornost: ${badge.count}`}
        >
          {collapsed ? '' : badge.count}
        </span>
      )}
    </button>
  );
}

/** Postranní panel: všechny moduly na jeden klik, s počtem věcí k vyřízení. */
export default function Sidebar({ screen, onSelect, svj, badges, collapsed, onToggleCollapsed, darkMode, onToggleTheme, onSearch }) {
  const houseNumber = (svj?.address || '').match(/\s(\d+[a-z]?(?:\/\d+[a-z]?)?)\s*(?:,|$)/i)?.[1] || 'SVJ';
  return (
    <div className={`sidebar ${collapsed ? 'is-collapsed' : ''}`}>
      <div className="flex items-center gap-3 px-1 pb-4 min-h-14">
        <span className="plate plate-brand" aria-hidden="true">{houseNumber}</span>
        {!collapsed && (
          <div className="min-w-0 leading-tight">
            <div className="font-semibold tracking-tight">SVJ Správce</div>
            <div className="text-2xs text-fg-3 truncate mt-0.5" title={svj?.name}>{svj?.address?.split(',')[0] || svj?.name || ''}</div>
          </div>
        )}
      </div>

      <button type="button" className="search-trigger" onClick={onSearch} aria-label="Hledat nebo spustit akci" title={collapsed ? 'Hledat (Ctrl+K)' : undefined}>
        <Search aria-hidden="true" />
        {!collapsed && (
          <>
            <span className="flex-1 text-left">Hledat…</span>
            <kbd>Ctrl K</kbd>
          </>
        )}
      </button>

      <nav className="flex-1 min-h-0 overflow-y-auto -mx-1 px-1" aria-label="Hlavní navigace">
        {NAV_GROUPS.map((group, i) => (
          <div key={group.label || i} className="mt-4">
            {group.label && (collapsed ? <hr className="border-line mx-2 mb-3" /> : <div className="nav-group">{group.label}</div>)}
            {group.items.map((item) => (
              <NavItem key={item.id} item={item} active={screen === item.id} badge={badges[item.id]} collapsed={collapsed} onSelect={onSelect} />
            ))}
          </div>
        ))}
      </nav>

      <div className="pt-3 mt-2 border-t border-line">
        <NavItem item={SETTINGS_ITEM} active={screen === SETTINGS_ITEM.id} badge={badges.settings} collapsed={collapsed} onSelect={onSelect} />
        <button type="button" onClick={onToggleTheme} className="nav-item" aria-label="Přepnout režim vzhledu" title={collapsed ? 'Přepnout režim vzhledu' : undefined}>
          {darkMode ? <Sun aria-hidden="true" /> : <Moon aria-hidden="true" />}
          {!collapsed && <span>{darkMode ? 'Světlý režim' : 'Tmavý režim'}</span>}
        </button>
        {onToggleCollapsed && (
          <button type="button" onClick={onToggleCollapsed} className="nav-item" aria-label={collapsed ? 'Rozbalit panel' : 'Sbalit panel'} title={collapsed ? 'Rozbalit panel' : undefined}>
            {collapsed ? <PanelLeftOpen aria-hidden="true" /> : <PanelLeftClose aria-hidden="true" />}
            {!collapsed && <span>Sbalit panel</span>}
          </button>
        )}
      </div>
    </div>
  );
}
