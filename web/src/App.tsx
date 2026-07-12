import { BrowserRouter, Route, Routes } from 'react-router-dom'
import Layout from '@/components/Layout'
import Runs from '@/pages/Runs'
import Compare from '@/pages/Compare'
import Scorecard from '@/pages/Scorecard'
import TimelinePage from '@/pages/Timeline'
import Transcripts from '@/pages/Transcripts'
import Failures from '@/pages/Failures'
import Showcase from '@/pages/Showcase'
import CompareRuns from '@/pages/CompareRuns'
import NewRun from '@/pages/NewRun'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<Runs />} />
          <Route path="/compare" element={<Compare />} />
          <Route path="/scorecard" element={<Scorecard />} />
          <Route path="/timeline" element={<TimelinePage />} />
          <Route path="/transcripts" element={<Transcripts />} />
          <Route path="/failures" element={<Failures />} />
          <Route path="/showcase" element={<Showcase />} />
          <Route path="/compare-runs" element={<CompareRuns />} />
          <Route path="/new-run" element={<NewRun />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
