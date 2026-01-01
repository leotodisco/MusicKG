import React, { useEffect, useRef } from 'react';
import { Network } from 'vis-network';

export function NetworkGraph({ data, onNodeClick }) {
  const containerRef = useRef(null);
  const networkRef = useRef(null);

  // Store callback in ref to avoid re-triggering effect on prop change
  const onNodeClickRef = useRef(onNodeClick);

  useEffect(() => {
    onNodeClickRef.current = onNodeClick;
  }, [onNodeClick]);

  useEffect(() => {
    console.log("NetworkGraph: useEffect triggered", { container: containerRef.current, dataNodes: data.nodes.length });
    if (containerRef.current && data.nodes.length > 0) {
      console.log("NetworkGraph: Initializing Network...");
      const options = {
        nodes: {
            shape: 'dot',
            size: 20,
            font: {
                size: 14,
                color: '#000000',
                face: 'Outfit' 
            },
            borderWidth: 2,
            shadow: true
        },
        edges: {
            width: 1,
            color: { inherit: 'from', opacity: 0.5 },
            smooth: { type: 'continuous' }
        },
        physics: {
            stabilization: {
                enabled: true,
                iterations: 1000
            },
            barnesHut: {
                gravitationalConstant: -8000,
                springConstant: 0.04,
                springLength: 95
            }
        },
        interaction: { hover: true }
      };

      try {
        if (networkRef.current) {
            networkRef.current.destroy();
        }
        networkRef.current = new Network(containerRef.current, data, options);
        console.log("NetworkGraph: Network instance created.");
      } catch (err) {
        console.error("NetworkGraph: Failed to create network", err);
      }

      networkRef.current.on("doubleClick", (params) => {
        if (params.nodes.length > 0) {
           const nodeId = params.nodes[0];
           const node = data.nodes.find(n => n.id === nodeId);
           if (node && onNodeClickRef.current) {
             onNodeClickRef.current(node.label);
           }
        }
      });
    } else {
        console.log("NetworkGraph: Skipping init. Container:", !!containerRef.current, "Nodes:", data.nodes.length);
    }
  }, [data]); // Removed onNodeClick from dependencies

  return <div ref={containerRef} style={{ height: '600px', width: '100%' }} />;
}
