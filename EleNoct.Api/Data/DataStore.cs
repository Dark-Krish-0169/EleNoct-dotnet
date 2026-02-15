using EleNoct.Api.Models;

namespace EleNoct.Api.Data;

public static class DataStore
{
    public static List<User> Users { get; } = new()
    {
        new User { Id = 1, Username = "admin", Password = "admin123", Role = "Admin", Email = "admin@elenoct.com", FullName = "System Admin" },
        new User { Id = 2, Username = "user1", Password = "user123", Role = "User", Email = "user1@elenoct.com", FullName = "Alice Johnson" },
        new User { Id = 3, Username = "user2", Password = "user234", Role = "User", Email = "user2@elenoct.com", FullName = "Bob Williams" }
    };

    public static List<MLModel> MLModels { get; } = new()
    {
        new MLModel
        {
            Id = 1, Name = "ChurnSense", Description = "Customer churn prediction engine — supports V1 (threshold-based) and V2 (SH+KNN drift detection) models",
            ModelType = "Classification", Status = "Deployed", CreatedBy = "admin", CreatedAt = DateTime.UtcNow.AddDays(-30),
            Accuracy = 94.2, Version = "2.0", TargetAudience = "B2B"
        },
        new MLModel
        {
            Id = 2, Name = "Product Recommender", Description = "Recommends products to end users based on browsing history",
            ModelType = "Recommendation", Status = "Deployed", CreatedBy = "admin", CreatedAt = DateTime.UtcNow.AddDays(-15),
            Accuracy = 88.3, Version = "1.4", TargetAudience = "B2C"
        },
        new MLModel
        {
            Id = 3, Name = "Revenue Forecaster", Description = "Forecasts quarterly revenue using time-series analysis",
            ModelType = "Regression", Status = "Training", CreatedBy = "admin", CreatedAt = DateTime.UtcNow.AddDays(-5),
            Accuracy = null, Version = "1.0", TargetAudience = "B2B"
        }
    };

    private static int _nextUserId = 4;
    private static int _nextModelId = 4;

    public static int NextUserId() => _nextUserId++;
    public static int NextModelId() => _nextModelId++;
}
