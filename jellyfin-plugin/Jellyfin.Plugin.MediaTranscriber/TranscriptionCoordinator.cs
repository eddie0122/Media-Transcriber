using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;

namespace Jellyfin.Plugin.MediaTranscriber;

/// <summary>
/// De-duplicates transcription jobs so that repeated clicks or timed-out browser
/// requests reuse the same job, and caches finished results for a while.
/// </summary>
internal sealed class TranscriptionCoordinator
{
    private static readonly TimeSpan ResultRetention = TimeSpan.FromHours(6);
    private const int MaxCompletedEntries = 50;

    private readonly ConcurrentDictionary<string, Entry> _entries = new(StringComparer.Ordinal);
    private readonly TimeProvider _timeProvider;

    /// <summary>
    /// Initializes a new instance of the <see cref="TranscriptionCoordinator"/> class.
    /// </summary>
    /// <param name="timeProvider">Clock used for retention bookkeeping.</param>
    internal TranscriptionCoordinator(TimeProvider timeProvider)
    {
        _timeProvider = timeProvider ?? throw new ArgumentNullException(nameof(timeProvider));
    }

    /// <summary>
    /// Gets the process-wide coordinator so that repeated provider instances share jobs.
    /// </summary>
    public static TranscriptionCoordinator Shared { get; } = new(TimeProvider.System);

    /// <summary>
    /// Returns the current or previous result for a key, or starts new work.
    /// </summary>
    /// <param name="key">Stable per-file, per-settings key.</param>
    /// <param name="work">Work to run. It receives a token controlled by the coordinator.</param>
    /// <param name="timeout">Total budget for the work.</param>
    /// <param name="callerToken">The caller's cancellation token; never stops the shared work.</param>
    /// <returns>The SRT text.</returns>
    public Task<string> GetOrStartAsync(
        string key,
        Func<CancellationToken, Task<string>> work,
        TimeSpan timeout,
        CancellationToken callerToken)
    {
        ArgumentException.ThrowIfNullOrEmpty(key);
        ArgumentNullException.ThrowIfNull(work);

        while (true)
        {
            EvictCompleted();

            if (!_entries.TryGetValue(key, out var entry))
            {
                var created = CreateEntry(work, timeout);
                if (!_entries.TryAdd(key, created))
                {
                    // Another caller won the race; reuse their entry.
                    continue;
                }

                // Start the work, then trim again: synchronously completed work may have
                // pushed us over the cap.
                var started = created.Lazy.Value;
                EvictCompleted();
                return started.WaitAsync(callerToken);
            }

            var task = entry.Lazy.Value;
            if (task.IsFaulted || task.IsCanceled)
            {
                // Drop the failed entry so the next attempt starts clean.
                _entries.TryRemove(new KeyValuePair<string, Entry>(key, entry));
                continue;
            }

            return task.WaitAsync(callerToken);
        }
    }

    /// <summary>
    /// Returns whether a key has a finished, successful result.
    /// </summary>
    /// <param name="key">Stable per-file, per-settings key.</param>
    public bool HasCompletedResult(string key)
    {
        EvictCompleted();

        if (!_entries.TryGetValue(key, out var entry))
        {
            return false;
        }

        return entry.Lazy.IsValueCreated && entry.Lazy.Value.IsCompletedSuccessfully;
    }

    private Entry CreateEntry(Func<CancellationToken, Task<string>> work, TimeSpan timeout)
    {
        var entry = new Entry();
        entry.Lazy = new Lazy<Task<string>>(
            async () =>
            {
                using var cts = new CancellationTokenSource(timeout);
                try
                {
                    return await work(cts.Token).ConfigureAwait(false);
                }
                finally
                {
                    Interlocked.Exchange(ref entry.CompletedUtcTicks, _timeProvider.GetUtcNow().UtcTicks);
                }
            },
            LazyThreadSafetyMode.ExecutionAndPublication);

        return entry;
    }

    private void EvictCompleted()
    {
        var now = _timeProvider.GetUtcNow();

        foreach (var pair in _entries)
        {
            var completedTicks = Interlocked.Read(ref pair.Value.CompletedUtcTicks);
            if (completedTicks >= 0 && now - new DateTimeOffset(completedTicks, TimeSpan.Zero) > ResultRetention)
            {
                _entries.TryRemove(new KeyValuePair<string, Entry>(pair.Key, pair.Value));
            }
        }

        var completed = _entries
            .Where(pair => Interlocked.Read(ref pair.Value.CompletedUtcTicks) >= 0)
            .OrderBy(pair => Interlocked.Read(ref pair.Value.CompletedUtcTicks))
            .ToList();

        for (var i = 0; i < completed.Count - MaxCompletedEntries; i++)
        {
            _entries.TryRemove(completed[i]);
        }
    }

    private sealed class Entry
    {
        public Lazy<Task<string>> Lazy { get; set; } = null!;

        public long CompletedUtcTicks = -1;
    }
}
