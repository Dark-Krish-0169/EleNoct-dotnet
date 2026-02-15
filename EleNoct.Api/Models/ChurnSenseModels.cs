namespace EleNoct.Api.Models;

public class AnalysisRequest
{
    public string Version { get; set; } = "v2"; // "v1" or "v2"
}

public class CustomerRisk
{
    public string CustomerId { get; set; } = "";
    public string Method { get; set; } = "";
    public double RiskScore { get; set; }
    public string RiskTier { get; set; } = "LOW"; // HIGH, MEDIUM, LOW
    public List<string> FlaggedMetrics { get; set; } = new();
    public List<string> DriftingMetrics { get; set; } = new();
    public string? TopIssue { get; set; }
    public double? Confidence { get; set; }
    public double? NearestDistance { get; set; }
    public Dictionary<string, object>? Details { get; set; }
}

public class AnalysisSummary
{
    public string Version { get; set; } = "";
    public string VersionLabel { get; set; } = "";
    public int TotalCustomers { get; set; }
    public int HighRisk { get; set; }
    public int MediumRisk { get; set; }
    public int LowRisk { get; set; }
    public DateTime AnalyzedAt { get; set; }
    public List<CustomerRisk> Customers { get; set; } = new();
}
