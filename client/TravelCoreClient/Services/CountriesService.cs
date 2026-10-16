using System;
using System.Collections.Generic;
using System.Net.Http.Json;
using System.Text;
using TravelCoreClient.Models;

namespace TravelCoreClient.Services
{
    public static class CountriesService
    {
        public static async Task<PageResult<CountryDto>> GetPageAsync(
            int page = 1, int size = 20, string? search = null)
        {
            var url = $"countries?page={page}&size={size}";
            if (!string.IsNullOrWhiteSpace(search))
                url += $"&search={Uri.EscapeDataString(search)}";

            var resp = await ApiClient.Http.GetAsync(url);
            await ApiErrors.ThrowIfErrorAsync(resp);
            return await resp.Content.ReadFromJsonAsync<PageResult<CountryDto>>() ?? new();
        }

        public static async Task<CountryDto?> GetByIdAsync(int id)
        {
            var resp = await ApiClient.Http.GetAsync($"countries/{id}");
            await ApiErrors.ThrowIfErrorAsync(resp);
            return await resp.Content.ReadFromJsonAsync<CountryDto>();
        }

        public static async Task<CountryDto?> CreateAsync(CountryRequest request)
        {
            var resp = await ApiClient.Http.PostAsJsonAsync("countries", request);
            await ApiErrors.ThrowIfErrorAsync(resp);
            return await resp.Content.ReadFromJsonAsync<CountryDto>();
        }

        public static async Task UpdateAsync(int id, CountryRequest request)
        {
            var resp = await ApiClient.Http.PutAsJsonAsync($"countries/{id}", request);
            await ApiErrors.ThrowIfErrorAsync(resp);
        }

        public static async Task DeleteAsync(int id)
        {
            var resp = await ApiClient.Http.DeleteAsync($"countries/{id}");
            await ApiErrors.ThrowIfErrorAsync(resp);
        }
    }
}