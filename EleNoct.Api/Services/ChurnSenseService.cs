using System.Diagnostics;
using System.Text.Json;
using EleNoct.Api.Models;

namespace EleNoct.Api.Services;

public class ChurnSenseService
{
    private AnalysisSummary? _cachedResult;
    private readonly string _scriptPath;
    private readonly string _defaultDataPath;
    private readonly string _uploadDir;

    public ChurnSenseService(IWebHostEnvironment env)
    {
        var projectDir = env.ContentRootPath;
        _scriptPath = Path.Combine(projectDir, "Scripts", "run_churnsense.py");
        _defaultDataPath = Path.Combine(projectDir, "Data", "synthetic_customers.csv");
        _uploadDir = Path.Combine(projectDir, "Data", "uploads");
        Directory.CreateDirectory(_uploadDir);
    }

    public async Task<AnalysisSummary> RunAnalysisAsync(
        string version = "v2",
        string? csvPath = null,
        double? threshold = null)
    {
        var dataPath = csvPath ?? _defaultDataPath;
        var reports = await CallPythonAsync(version, dataPath, threshold);
        var summary = BuildSummary(reports, version);
        _cachedResult = summary;
        return summary;
    }

    public async Task<string> SaveUploadedFileAsync(Stream fileStream, string fileName)
    {
        var safeName = $"{Guid.NewGuid():N}_{Path.GetFileName(fileName)}";
        var filePath = Path.Combine(_uploadDir, safeName);
        using var fs = new FileStream(filePath, FileMode.Create);
        await fileStream.CopyToAsync(fs);
        return filePath;
    }

    public AnalysisSummary? GetCachedResults() => _cachedResult;

    public CustomerRisk? GetCustomer(string customerId)
    {
        return _cachedResult?.Customers.FirstOrDefault(
            c => c.CustomerId.Equals(customerId, StringComparison.OrdinalIgnoreCase));
    }

    private async Task<List<CustomerRisk>> CallPythonAsync(
        string version, string dataPath, double? threshold)
    {
        var args = $"\"{_scriptPath}\" --version {version} --input \"{dataPath}\"";
        if (threshold.HasValue && version == "v1")
        {
            args += $" --threshold {threshold.Value}";
        }

        var psi = new ProcessStartInfo
        {
            FileName = "python",
            Arguments = args,
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            CreateNoWindow = true,
        };

        using var process = new Process();
        process.StartInfo = psi;

        var stdout = new System.Text.StringBuilder();
        var stderr = new System.Text.StringBuilder();

        process.OutputDataReceived += (_, e) => { if (e.Data != null) stdout.AppendLine(e.Data); };
        process.ErrorDataReceived += (_, e) => { if (e.Data != null) stderr.AppendLine(e.Data); };

        process.Start();
        process.BeginOutputReadLine();
        process.BeginErrorReadLine();

        var exited = await Task.Run(() => process.WaitForExit(300_000));
        if (!exited)
        {
            process.Kill();
            throw new Exception("ChurnSense timed out after 300 seconds");
        }

        var output = stdout.ToString().Trim();
        var errors = stderr.ToString().Trim();

        if (process.ExitCode != 0)
            throw new Exception($"ChurnSense failed (exit {process.ExitCode}): {errors}");

        if (string.IsNullOrEmpty(output))
            throw new Exception($"ChurnSense returned empty output. Stderr: {errors}");

        var options = new JsonSerializerOptions { PropertyNameCaseInsensitive = true };
        var rawReports = JsonSerializer.Deserialize<List<JsonElement>>(output, options)
            ?? throw new Exception("Failed to parse ChurnSense JSON output");

        return rawReports.Select(ParseReport).ToList();
    }

    private static CustomerRisk ParseReport(JsonElement el)
    {
        var risk = new CustomerRisk
        {
            CustomerId = el.GetProperty("customer_id").GetString() ?? "",
            Method = el.GetProperty("method").GetString() ?? "",
            RiskScore = el.GetProperty("risk_score").GetDouble(),
            RiskTier = el.GetProperty("risk_tier").GetString() ?? "LOW",
        };

        if (el.TryGetProperty("flagged_metrics", out var flagged))
            risk.FlaggedMetrics = flagged.EnumerateArray()
                .Select(f => f.GetString() ?? "").ToList();

        if (el.TryGetProperty("drifting_metrics", out var drifting))
            risk.DriftingMetrics = drifting.EnumerateArray()
                .Select(d => d.GetString() ?? "").ToList();

        risk.TopIssue = risk.FlaggedMetrics.FirstOrDefault()
            ?? risk.DriftingMetrics.FirstOrDefault();

        if (el.TryGetProperty("confidence", out var conf))
            risk.Confidence = conf.GetDouble();

        if (el.TryGetProperty("nearest_distance", out var nd))
            risk.NearestDistance = nd.GetDouble();

        if (el.TryGetProperty("details", out var details))
        {
            risk.Details = new Dictionary<string, object>();
            foreach (var prop in details.EnumerateObject())
            {
                risk.Details[prop.Name] = prop.Value.ToString();
            }
        }

        return risk;
    }

    private static AnalysisSummary BuildSummary(List<CustomerRisk> customers, string version)
    {
        return new AnalysisSummary
        {
            Version = version,
            VersionLabel = version == "v1" ? "V1 — Threshold" : "V2 — SH+KNN Drift",
            TotalCustomers = customers.Count,
            HighRisk = customers.Count(c => c.RiskTier == "HIGH"),
            MediumRisk = customers.Count(c => c.RiskTier == "MEDIUM"),
            LowRisk = customers.Count(c => c.RiskTier == "LOW"),
            AnalyzedAt = DateTime.UtcNow,
            Customers = customers.OrderByDescending(c => c.RiskScore).ToList(),
        };
    }
}
