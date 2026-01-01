import React, { useState } from 'react';
import { NetworkGraph } from './components/NetworkGraph';
import { Search, Loader2 } from 'lucide-react';
import './index.css';

const API_BASE = "http://127.0.0.1:8000";

function App() {
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(false);
  const [graphData, setGraphData] = useState({ nodes: [], edges: [] });
  const [showDashboard, setShowDashboard] = useState(false);
  const [inspiredList, setInspiredList] = useState([]);

  const searchArtist = async (artistName) => {
    if (!artistName) return;
    setLoading(true);
    setShowDashboard(false);
    setQuery(artistName);

    try {
      // Fetch paths (list of lists of strings)
      const paths = await fetch(`${API_BASE}/inspired_by/${encodeURIComponent(artistName)}`)
        .then(res => res.json());

      const nodesMap = new Map();
      const newEdges = [];
      const edgeSet = new Set(); // To avoid duplicates

      // Add Main Artist Node (from query) if not in paths, or just handle inside loop
      // But query might be lowercase vs DB case, so let's rely on paths primarily but ensure start node exists.
      
      paths.forEach(path => {
         // path is like ["Kanye West", "Jay-Z", "Linkin Park"]
         path.forEach((nodeName, index) => {
             // Add Node
             if (!nodesMap.has(nodeName)) {
                 const isMain = nodeName.toLowerCase() === artistName.toLowerCase();
                 nodesMap.set(nodeName, {
                    id: nodeName, // Use name as ID for simplicity in merging
                    label: nodeName,
                    color: isMain ? { background: '#008CC1', border: '#005F86' } : { background: '#F79767', border: '#C46D3E' },
                    size: isMain ? 30 : 25,
                    font: { size: 14, color: '#000000', strokeWidth: 2, strokeColor: '#ffffff' },
                    borderWidth: 2,
                    shape: 'dot' 
                 });
             }

             // Add Edge to previous node
             if (index > 0) {
                 const from = path[index - 1];
                 const to = nodeName;
                 const edgeId = `${from}->${to}`;
                 if (!edgeSet.has(edgeId)) {
                     edgeSet.add(edgeId);
                     newEdges.push({
                        from: from,
                        to: to,
                        label: 'INSPIRED_BY',
                        font: { align: 'middle', size: 10, strokeWidth: 0, color: '#999' },
                        color: { color: '#A5ABB6' }, 
                        arrows: 'to'
                     });
                 }
             }
         });
      });

      // If no paths found but we want to show the searched node at least?
      if (nodesMap.size === 0) {
          nodesMap.set(artistName, {
            id: artistName,
            label: artistName,
            color: { background: '#008CC1', border: '#005F86' },
            size: 30,
            font: { size: 14, color: '#000000' },
            shape: 'dot'
          });
      }

      const newNodes = Array.from(nodesMap.values());
      
      // Update List (Extract unique inspired artists distinct from main)
      const uniqueInspired = newNodes.filter(n => n.label.toLowerCase() !== artistName.toLowerCase()).map(n => n.label);
      setInspiredList(uniqueInspired);

      setGraphData({ nodes: newNodes, edges: newEdges });
      console.log("App: Graph Data Updated", { nodes: newNodes.length, edges: newEdges.length });
      setShowDashboard(true);

    } catch (error) {
      console.error("Search failed:", error);
      alert("Failed to fetch data");
    } finally {
      setLoading(false);
    }
  };

  const handleKeyPress = (e) => {
    if (e.key === 'Enter') searchArtist(query);
  };

  return (
    <div className="container">
      <div className="glass-background"></div>

      <header className="header">
        <h1>MusicKG</h1>
        <p className="subtitle">Explore Musical Connections</p>
      </header>

      <section className="search-section">
        <div className="search-box">
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyPress={handleKeyPress}
            placeholder="Search for an artist (e.g. Drake)..."
          />
          <button onClick={() => searchArtist(query)}>
            {loading ? <Loader2 className="animate-spin" /> : <Search size={20} />}
          </button>
        </div>
      </section>

      {showDashboard && (
        <section className="dashboard fade-in">
          <div className="main-visual">
            <div className="glass-panel graph-container">
              <NetworkGraph data={graphData} onNodeClick={(label) => searchArtist(label)} />
            </div>
          </div>

          <div className="details-panel">
            <div className="glass-panel list-container">
              <h3>Inspired By</h3>
              <ul className="artist-list">
                {inspiredList.length === 0 ? <li>No data</li> : 
                  inspiredList.map((artist, i) => (
                    <li key={i} onClick={() => searchArtist(artist)}>{artist}</li>
                  ))
                }
              </ul>
            </div>
          </div>
        </section>
      )}
    </div>
  );
}

export default App;
