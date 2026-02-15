namespace EleNoct.Api.Models;

public class MLModel
{
    public int Id { get; set; }
    public string Name { get; set; } = string.Empty;
    public string Description { get; set; } = string.Empty;
    public string ModelType { get; set; } = string.Empty; // Classification, Regression, NLP, etc.
    public string Status { get; set; } = "Draft"; // Draft, Training, Ready, Deployed
    public string CreatedBy { get; set; } = string.Empty;
    public DateTime CreatedAt { get; set; } = DateTime.UtcNow;
    public double? Accuracy { get; set; }
    public string Version { get; set; } = "1.0";
    public string TargetAudience { get; set; } = "B2B"; // B2B or B2C
}
