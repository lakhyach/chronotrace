// Package tracewriter writes canonical UAS-style agent-session JSONL events.
package tracewriter

import (
	"bufio"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"sync"
)

const maxEventBytes = 16 << 20

type Writer struct {
	mu     sync.Mutex
	out    *bufio.Writer
	closed bool
}

func New(dst io.Writer, unified bool) (*Writer, error) {
	w := &Writer{out: bufio.NewWriter(dst)}
	if unified {
		if err := w.writeLocked(map[string]any{
			"type":       "session.format",
			"data":       map[string]any{"version": 1},
			"provenance": map[string]any{"component": "collector", "phase": "conclusion", "path": "usage/aw_session.jsonl", "index": 0},
		}); err != nil {
			return nil, err
		}
	}
	return w, nil
}

func (w *Writer) Record(eventType string, data map[string]any, metadata map[string]any) error {
	if eventType == "" {
		return errors.New("event type must be non-empty")
	}
	if data == nil {
		return errors.New("event data must be an object")
	}
	w.mu.Lock()
	defer w.mu.Unlock()
	if w.closed {
		return io.ErrClosedPipe
	}
	event := make(map[string]any, len(metadata)+2)
	event["type"] = eventType
	for key, value := range metadata {
		if key == "type" || key == "data" {
			return fmt.Errorf("metadata cannot override event field %q", key)
		}
		event[key] = value
	}
	event["data"] = data
	return w.writeLocked(event)
}

func (w *Writer) writeLocked(event map[string]any) error {
	line, err := json.Marshal(event)
	if err != nil {
		return fmt.Errorf("marshal trace event: %w", err)
	}
	if len(line)+1 > maxEventBytes {
		return fmt.Errorf("event exceeds %d bytes", maxEventBytes)
	}
	if _, err = w.out.Write(line); err != nil {
		return err
	}
	return w.out.WriteByte('\n')
}

func (w *Writer) Close() error {
	w.mu.Lock()
	defer w.mu.Unlock()
	if w.closed {
		return nil
	}
	w.closed = true
	return w.out.Flush()
}
