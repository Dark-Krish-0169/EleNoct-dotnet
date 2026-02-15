using EleNoct.Api.Models;
using EleNoct.Api.Services;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;

namespace EleNoct.Api.Controllers;

[ApiController]
[Route("api/[controller]")]
[Authorize]
public class ChurnSenseController : ControllerBase
{
    private readonly ChurnSenseService _service;

    public ChurnSenseController(ChurnSenseService service)
    {
        _service = service;
    }

    /// <summary>Run ChurnSense analysis with file upload</summary>
    [HttpPost("analyze")]
    [DisableRequestSizeLimit]
    public async Task<IActionResult> Analyze(
        [FromForm] IFormFile? file,
        [FromForm] string version = "v2",
        [FromForm] double? threshold = null)
    {
        try
        {
            string? csvPath = null;

            if (file != null && file.Length > 0)
            {
                csvPath = await _service.SaveUploadedFileAsync(file.OpenReadStream(), file.FileName);
            }

            var result = await _service.RunAnalysisAsync(version, csvPath, threshold);
            return Ok(ApiResponse<AnalysisSummary>.Ok(result, "Analysis complete"));
        }
        catch (Exception ex)
        {
            return StatusCode(500, ApiResponse<string>.Fail($"Analysis failed: {ex.Message}"));
        }
    }

    /// <summary>Get cached analysis results</summary>
    [HttpGet("results")]
    public IActionResult GetResults()
    {
        var results = _service.GetCachedResults();
        if (results == null)
            return NotFound(ApiResponse<string>.Fail("No analysis results cached. Run an analysis first."));
        return Ok(ApiResponse<AnalysisSummary>.Ok(results));
    }

    /// <summary>Get a single customer from cached results</summary>
    [HttpGet("customers/{customerId}")]
    public IActionResult GetCustomer(string customerId)
    {
        var customer = _service.GetCustomer(customerId);
        if (customer == null)
            return NotFound(ApiResponse<string>.Fail("Customer not found in cached results."));
        return Ok(ApiResponse<CustomerRisk>.Ok(customer));
    }
}
