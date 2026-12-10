using System;
using System.Threading;
using System.Threading.Tasks;
using Xunit;

namespace Jellyfin.Plugin.MediaTranscriber.Tests;

public class TranscriptionCoordinatorTests
{
    private static readonly TimeSpan Timeout = TimeSpan.FromSeconds(30);

    [Fact]
    public async Task GetOrStartAsync_DeduplicatesConcurrentCallers()
    {
        var coordinator = new TranscriptionCoordinator(TimeProvider.System);
        var gate = new TaskCompletionSource<string>(TaskCreationOptions.RunContinuationsAsynchronously);
        var started = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var calls = 0;

        async Task<string> Work(CancellationToken ct)
        {
            Interlocked.Increment(ref calls);
            started.TrySetResult();
            return await gate.Task.WaitAsync(ct);
        }

        var first = coordinator.GetOrStartAsync("key", Work, Timeout, CancellationToken.None);
        await started.Task;

        var second = coordinator.GetOrStartAsync("key", Work, Timeout, CancellationToken.None);

        gate.SetResult("srt");
        Assert.Equal("srt", await first);
        Assert.Equal("srt", await second);
        Assert.Equal(1, calls);
    }

    [Fact]
    public async Task GetOrStartAsync_CallerCancellation_DoesNotCancelSharedWork()
    {
        var coordinator = new TranscriptionCoordinator(TimeProvider.System);
        var gate = new TaskCompletionSource<string>(TaskCreationOptions.RunContinuationsAsynchronously);
        var started = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);

        async Task<string> Work(CancellationToken ct)
        {
            started.TrySetResult();
            return await gate.Task.WaitAsync(ct);
        }

        using var callerCts = new CancellationTokenSource();
        var first = coordinator.GetOrStartAsync("key", Work, Timeout, callerCts.Token);
        await started.Task;

        callerCts.Cancel();
        await Assert.ThrowsAnyAsync<OperationCanceledException>(() => first);

        // The shared work was not cancelled: a second caller still gets the result.
        var second = coordinator.GetOrStartAsync("key", Work, Timeout, CancellationToken.None);
        gate.SetResult("srt");
        Assert.Equal("srt", await second);
    }

    [Fact]
    public async Task GetOrStartAsync_FailedWork_IsRerunByNextCall()
    {
        var coordinator = new TranscriptionCoordinator(TimeProvider.System);
        var calls = 0;

        Task<string> Work(CancellationToken ct)
        {
            if (Interlocked.Increment(ref calls) == 1)
            {
                throw new InvalidOperationException("boom");
            }

            return Task.FromResult("ok");
        }

        await Assert.ThrowsAsync<InvalidOperationException>(() =>
            coordinator.GetOrStartAsync("key", Work, Timeout, CancellationToken.None));

        Assert.Equal("ok", await coordinator.GetOrStartAsync("key", Work, Timeout, CancellationToken.None));
        Assert.Equal(2, calls);
    }

    [Fact]
    public async Task GetOrStartAsync_CompletedResult_IsReused()
    {
        var coordinator = new TranscriptionCoordinator(TimeProvider.System);
        var calls = 0;

        Task<string> Work(CancellationToken ct)
        {
            Interlocked.Increment(ref calls);
            return Task.FromResult("srt");
        }

        Assert.Equal("srt", await coordinator.GetOrStartAsync("key", Work, Timeout, CancellationToken.None));
        Assert.True(coordinator.HasCompletedResult("key"));
        Assert.Equal("srt", await coordinator.GetOrStartAsync("key", Work, Timeout, CancellationToken.None));
        Assert.Equal(1, calls);
    }

    [Fact]
    public async Task GetOrStartAsync_DoesNotExposeRunningResultAsReady()
    {
        var coordinator = new TranscriptionCoordinator(TimeProvider.System);
        var gate = new TaskCompletionSource<string>(TaskCreationOptions.RunContinuationsAsynchronously);

        var running = coordinator.GetOrStartAsync("key", _ => gate.Task, Timeout, CancellationToken.None);
        Assert.False(coordinator.HasCompletedResult("key"));

        gate.SetResult("srt");
        await running;
        Assert.True(coordinator.HasCompletedResult("key"));
    }

    [Fact]
    public async Task GetOrStartAsync_TimeoutCancelsWork()
    {
        var coordinator = new TranscriptionCoordinator(TimeProvider.System);

        await Assert.ThrowsAnyAsync<OperationCanceledException>(() =>
            coordinator.GetOrStartAsync(
                "key",
                async ct => { await Task.Delay(System.Threading.Timeout.InfiniteTimeSpan, ct); return "never"; },
                TimeSpan.FromMilliseconds(50),
                CancellationToken.None));
    }

    [Fact]
    public async Task GetOrStartAsync_EvictsResultsOlderThanSixHours()
    {
        var clock = new TestTimeProvider(new DateTimeOffset(2026, 1, 1, 0, 0, 0, TimeSpan.Zero));
        var coordinator = new TranscriptionCoordinator(clock);

        Assert.Equal("srt", await coordinator.GetOrStartAsync("key", _ => Task.FromResult("srt"), Timeout, CancellationToken.None));
        Assert.True(coordinator.HasCompletedResult("key"));

        clock.Now = clock.Now.AddHours(7);
        Assert.Equal("srt", await coordinator.GetOrStartAsync("other", _ => Task.FromResult("srt"), Timeout, CancellationToken.None));

        Assert.False(coordinator.HasCompletedResult("key"));
    }

    [Fact]
    public async Task GetOrStartAsync_KeepsAtMostFiftyCompletedEntries()
    {
        var clock = new TestTimeProvider(new DateTimeOffset(2026, 1, 1, 0, 0, 0, TimeSpan.Zero));
        var coordinator = new TranscriptionCoordinator(clock);

        for (var i = 0; i < 55; i++)
        {
            clock.Now = clock.Now.AddSeconds(1);
            var key = "key" + i;
            Assert.Equal("srt", await coordinator.GetOrStartAsync(key, _ => Task.FromResult("srt"), Timeout, CancellationToken.None));
        }

        Assert.False(coordinator.HasCompletedResult("key0"));
        Assert.False(coordinator.HasCompletedResult("key4"));
        Assert.True(coordinator.HasCompletedResult("key5"));
        Assert.True(coordinator.HasCompletedResult("key54"));
    }

    private sealed class TestTimeProvider : TimeProvider
    {
        public TestTimeProvider(DateTimeOffset now) => Now = now;

        public DateTimeOffset Now { get; set; }

        public override DateTimeOffset GetUtcNow() => Now;
    }
}
