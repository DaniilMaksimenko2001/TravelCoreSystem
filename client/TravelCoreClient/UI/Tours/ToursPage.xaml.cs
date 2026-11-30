using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Globalization;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Data;
using TravelCoreClient.Models;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    /// <summary>
    /// Interaction logic for ToursPage.xaml
    /// </summary>
    public partial class ToursPage : Page
    {
        private List<TourDto> _allTours = new();
        private ICollectionView? _toursView;

        public ToursPage()
        {
            InitializeComponent();
        }

        private void Add_Click(object sender, RoutedEventArgs e)
        {
            NavigationService.Navigate(new TourCreatePage());
        }

        private async void Refresh_Click(object sender, RoutedEventArgs e)
            => await LoadToursAsync();

        private void SearchBox_TextChanged(object sender, TextChangedEventArgs e)
        {
            if (IsLoaded)
                ApplyFilter();
        }

        private void ClearSearch_Click(object sender, RoutedEventArgs e) =>
            SearchBox.Clear();

        private async void Page_Loaded(object sender, RoutedEventArgs e)
        {
            await LoadToursAsync();
        }

        private async Task LoadToursAsync()
        {
            try
            {
                RefreshButton.IsEnabled = false;
                ToursGrid.ItemsSource = null;
                ToursGrid.Visibility = Visibility.Visible;
                Progress.Visibility = Visibility.Visible;
                ErrorBanner.Visibility = Visibility.Collapsed;

                var tours = await ToursService.GetAllAsync();

                var countryIds = tours
                    .Select(tour => tour.CountryId)
                    .Distinct()
                    .ToList();
                var countries = await Task.WhenAll(
                    countryIds.Select(CountriesService.GetByIdAsync));
                var countryNames = countries
                    .Where(country => country != null)
                    .ToDictionary(country => country!.Id, country => country!.Name);

                foreach (var tour in tours)
                {
                    tour.CountryName = countryNames.TryGetValue(tour.CountryId, out var name)
                        ? name
                        : "Неизвестная страна";
                }

                var sortDescriptions = _toursView?.SortDescriptions.ToList()
                    ?? new List<SortDescription>();
                _allTours = tours;
                _toursView = CollectionViewSource.GetDefaultView(_allTours);
                foreach (var sortDescription in sortDescriptions)
                    _toursView.SortDescriptions.Add(sortDescription);
                _toursView.Filter = TourMatchesSearch;
                ToursGrid.ItemsSource = _toursView;

                TotalCountText.Text = tours.Count.ToString();
                UpcomingCountText.Text = tours.Count(t => t.StartDate >= DateOnly.FromDateTime(DateTime.Today)).ToString();
                ApplyFilter();
                StatusText.Text = $"Загружено туров: {tours.Count}";
            }
            catch (Exception ex)
            {
                ErrorText.Text = ApiErrors.Describe(ex);
                ErrorBanner.Visibility = Visibility.Visible;
                StatusText.Text = "Не удалось загрузить туры.";
            }
            finally
            {
                RefreshButton.IsEnabled = true;
                Progress.Visibility = Visibility.Collapsed;
            }
        }

        private void ApplyFilter()
        {
            _toursView?.Refresh();
            var filteredCount = _toursView?.Cast<TourDto>().Count() ?? 0;
            FilteredCountText.Text = filteredCount.ToString();
            ResultCountText.Text = $"Найдено: {filteredCount} из {_allTours.Count}";
            EmptyState.Text = SearchBox.Text.Trim().Length > 0
                ? "Ничего не найдено"
                : "Туры не найдены.";
            EmptyState.Visibility = filteredCount == 0
                ? Visibility.Visible
                : Visibility.Collapsed;
            ToursGrid.Visibility = filteredCount == 0
                ? Visibility.Collapsed
                : Visibility.Visible;
        }

        private bool TourMatchesSearch(object item)
        {
            if (item is not TourDto tour)
                return false;

            var query = SearchBox.Text.Trim();
            if (query.Length == 0)
                return true;

            var culture = CultureInfo.CurrentCulture;
            return Contains(tour.Name, query) ||
                   Contains(tour.CountryName, query) ||
                   Contains(tour.Type, query) ||
                   Contains(tour.TypeDisplay, query) ||
                   Contains(tour.ActiveDisplay, query) ||
                   Contains(tour.StartDateDisplay, query) ||
                   Contains(tour.EndDateDisplay, query) ||
                   Contains(tour.DurationDays.ToString(culture), query) ||
                   Contains(tour.BasePrice.ToString("N2", culture), query) ||
                   Contains(tour.BasePrice.ToString("0.##", culture), query) ||
                   Contains(tour.BasePrice.ToString("0.##", CultureInfo.InvariantCulture), query);
        }

        private static bool Contains(string? value, string query) =>
            value?.Contains(query, StringComparison.OrdinalIgnoreCase) == true;
    }
}
