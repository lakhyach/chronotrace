package tracewriter

import (
	"bufio"
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"sync"
	"testing"
)

func TestConcurrentWritesStayValidJSONL(t *testing.T) {
	var output bytes.Buffer
	w, err := New(&output, true)
	if err != nil {
		t.Fatal(err)
	}
	const events = 128
	var group sync.WaitGroup
	for i := 0; i < events; i++ {
		group.Add(1)
		go func(i int) {
			defer group.Done()
			if err := w.Record("assistant.message", map[string]any{"content": i}, map[string]any{"id": i}); err != nil {
				t.Error(err)
			}
		}(i)
	}
	group.Wait()
	if err = w.Close(); err != nil {
		t.Fatal(err)
	}
	scanner := bufio.NewScanner(&output)
	count := 0
	for scanner.Scan() {
		var event map[string]any
		if err := json.Unmarshal(scanner.Bytes(), &event); err != nil {
			t.Fatal(err)
		}
		if event["data"] == nil {
			t.Fatal("event missing data")
		}
		count++
	}
	if err = scanner.Err(); err != nil {
		t.Fatal(err)
	}
	if count != events+1 {
		t.Fatalf("got %d records, want %d including header", count, events+1)
	}
	if err = w.Record("user.message", map[string]any{"content": "late"}, nil); !errors.Is(err, io.ErrClosedPipe) {
		t.Fatalf("got %v, want closed pipe", err)
	}
}
