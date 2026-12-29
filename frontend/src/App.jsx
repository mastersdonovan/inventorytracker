import { useState } from 'react'
import Variables from './components/Variables'
import WeeklyEntry from './components/WeeklyEntry'
import Results from './components/Results'
import Insights from './components/Insights'
import './App.css'

const TABS = ['Items', 'Weekly Entry', 'Results', 'Insights']

export default function App() {
  const [tab, setTab] = useState('Items')

  return (
    <div className="app">
      <header>
        <h1>Inventory Tracker</h1>
        <nav aria-label="Sections">
          {TABS.map(t => (
            <button key={t} type="button" aria-current={tab === t ? 'page' : undefined}
              onClick={() => setTab(t)}>
              {t}
            </button>
          ))}
        </nav>
      </header>
      <main>
        {tab === 'Items'        && <Variables />}
        {tab === 'Weekly Entry' && <WeeklyEntry onAddItems={() => setTab('Items')} />}
        {tab === 'Results'      && <Results />}
        {tab === 'Insights'     && <Insights />}
      </main>
    </div>
  )
}
