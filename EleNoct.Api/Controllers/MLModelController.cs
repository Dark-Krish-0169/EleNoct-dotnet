using System.Security.Claims;
using EleNoct.Api.Data;
using EleNoct.Api.Models;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;

namespace EleNoct.Api.Controllers;

[ApiController]
[Route("api/[controller]")]
[Authorize]
public class MLModelController : ControllerBase
{
    [HttpGet]
    public IActionResult GetAll()
    {
        return Ok(ApiResponse<List<MLModel>>.Ok(DataStore.MLModels));
    }

    [HttpGet("{id}")]
    public IActionResult GetById(int id)
    {
        var model = DataStore.MLModels.FirstOrDefault(m => m.Id == id);
        if (model == null)
            return NotFound(ApiResponse<string>.Fail("Model not found"));
        return Ok(ApiResponse<MLModel>.Ok(model));
    }

    [HttpPost]
    [Authorize(Roles = "Admin")]
    public IActionResult Create([FromBody] MLModel model)
    {
        model.Id = DataStore.NextModelId();
        model.CreatedAt = DateTime.UtcNow;
        model.CreatedBy = User.FindFirst(ClaimTypes.Name)?.Value ?? "unknown";
        DataStore.MLModels.Add(model);
        return CreatedAtAction(nameof(GetById), new { id = model.Id },
            ApiResponse<MLModel>.Ok(model, "Model created successfully"));
    }

    [HttpPut("{id}")]
    [Authorize(Roles = "Admin")]
    public IActionResult Update(int id, [FromBody] MLModel updated)
    {
        var model = DataStore.MLModels.FirstOrDefault(m => m.Id == id);
        if (model == null)
            return NotFound(ApiResponse<string>.Fail("Model not found"));

        model.Name = updated.Name;
        model.Description = updated.Description;
        model.ModelType = updated.ModelType;
        model.Status = updated.Status;
        model.Accuracy = updated.Accuracy;
        model.Version = updated.Version;
        model.TargetAudience = updated.TargetAudience;

        return Ok(ApiResponse<MLModel>.Ok(model, "Model updated successfully"));
    }

    [HttpDelete("{id}")]
    [Authorize(Roles = "Admin")]
    public IActionResult Delete(int id)
    {
        var model = DataStore.MLModels.FirstOrDefault(m => m.Id == id);
        if (model == null)
            return NotFound(ApiResponse<string>.Fail("Model not found"));

        DataStore.MLModels.Remove(model);
        return Ok(ApiResponse<string>.Ok("Deleted", "Model deleted successfully"));
    }
}
