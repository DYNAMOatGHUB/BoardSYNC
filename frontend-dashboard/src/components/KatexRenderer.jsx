import React, { useEffect, useRef } from 'react';
import katex from 'katex';

export const KatexRenderer = ({ math, displayMode = true }) => {
  const containerRef = useRef(null);

  useEffect(() => {
    if (containerRef.current && math) {
      try {
        katex.render(math, containerRef.current, {
          displayMode,
          throwOnError: false
        });
      } catch (err) {
        if (containerRef.current) {
          containerRef.current.innerText = math;
        }
      }
    }
  }, [math, displayMode]);

  return <div ref={containerRef} className="katex-container" style={{ margin: '8px 0', color: '#c7d2fe' }} />;
};
