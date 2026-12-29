import React from 'react';

/** Chyba v jedné obrazovce neshodí celé okno: menu zůstane a dá se pokračovat jinde. */
export default class ErrorBoundary extends React.Component {
  state = { error: null };

  static getDerivedStateFromError(error) {
    return { error };
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="panel p-6 max-w-xl">
        <h1 className="text-lg font-semibold">Tuto obrazovku se nepodařilo zobrazit</h1>
        <p className="text-sm text-fg-2 mt-2">Uložená data jsou v pořádku. Zkuste obrazovku otevřít znovu, nebo pokračujte jinou v menu.</p>
        <p className="text-xs text-fg-3 mt-2 break-words">{String(this.state.error?.message || this.state.error)}</p>
        <button type="button" className="btn btn-primary mt-4" onClick={() => this.setState({ error: null })}>Otevřít znovu</button>
      </div>
    );
  }
}
