using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using TravelCoreClient.Models;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    public partial class CountriesPage : Page
    {
        private List<CountryDto> _all = new();
        private bool _busy;

        public CountriesPage()
        {
            InitializeComponent();
            Loaded += async (_, _) => await LoadAsync();
        }

        private CountryDto? Selected => CountriesGrid.SelectedItem as CountryDto;

        private async void RefreshButton_Click(object sender, RoutedEventArgs e) => await LoadAsync();

        private async Task LoadAsync()
        {
            SetBusy(true);
            ErrorBanner.Visibility = Visibility.Collapsed;
            try
            {
                var countries = new List<CountryDto>();
                var page = 1;
                int total;
                var receivedCount = 0;
                do
                {
                    var result = await CountriesService.GetPageAsync(page: page, size: 100);
                    countries.AddRange(result.Items);
                    total = result.Total;
                    receivedCount = result.Items.Count;
                    page++;
                }
                while (countries.Count < total && receivedCount > 0);

                _all = countries;
                CountText.Text = $"Всего стран: {_all.Count}";
                ApplyFilter();
            }
            catch (Exception ex)
            {
                if (!ApiErrors.IsUnauthorized(ex))
                {
                    _all = new();
                    CountText.Text = "Список стран недоступен";
                    ErrorText.Text = ApiErrors.Describe(ex);
                    ErrorBanner.Visibility = Visibility.Visible;
                    StatusText.Text = "Не удалось загрузить страны.";
                    CountriesGrid.ItemsSource = null;
                    EmptyState.Text = "Данные не загружены.";
                    EmptyState.Visibility = Visibility.Visible;
                }
            }
            finally
            {
                SetBusy(false);
            }
        }

        private void ApplyFilter()
        {
            var query = SearchBox.Text.Trim();
            var result = _all
                .Where(country => query.Length == 0 ||
                                  Contains(country.Name, query) || Contains(country.Code, query))
                .ToList();
            CountriesGrid.ItemsSource = result;
            EmptyState.Text = query.Length == 0 ? "В справочнике пока нет стран." : "Страны не найдены.";
            EmptyState.Visibility = result.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
            StatusText.Text = query.Length == 0
                ? $"Показано стран: {result.Count}"
                : $"Найдено: {result.Count} из {_all.Count}";
            UpdateButtons();
        }

        private static bool Contains(string? value, string query) =>
            value?.Contains(query, StringComparison.CurrentCultureIgnoreCase) == true;

        private void SetBusy(bool busy)
        {
            _busy = busy;
            Progress.Visibility = busy ? Visibility.Visible : Visibility.Collapsed;
            AddButton.IsEnabled = RefreshButton.IsEnabled = SearchBox.IsEnabled = !busy;
            UpdateButtons();
        }

        private void UpdateButtons()
        {
            EditButton.IsEnabled = DeleteButton.IsEnabled = !_busy && Selected is not null;
        }

        private void CountriesGrid_SelectionChanged(object sender, SelectionChangedEventArgs e) =>
            UpdateButtons();

        private void SearchBox_TextChanged(object sender, TextChangedEventArgs e)
        {
            if (CountriesGrid is not null) ApplyFilter();
        }

        private void AddButton_Click(object sender, RoutedEventArgs e) =>
            NavigationService?.Navigate(new CountryEditPage());

        private void EditButton_Click(object sender, RoutedEventArgs e) => EditSelected();

        private void CountriesGrid_DoubleClick(object sender, MouseButtonEventArgs e) => EditSelected();

        private void EditSelected()
        {
            if (Selected is { } country)
                NavigationService?.Navigate(new CountryEditPage(country));
        }

        private async void DeleteButton_Click(object sender, RoutedEventArgs e)
        {
            if (Selected is not { } country) return;

            var answer = MessageBox.Show($"Удалить страну «{country.Name}»?",
                "Подтверждение", MessageBoxButton.YesNo, MessageBoxImage.Question);
            if (answer != MessageBoxResult.Yes) return;

            SetBusy(true);
            try
            {
                await CountriesService.DeleteAsync(country.Id);
                await LoadAsync();
            }
            catch (Exception ex)
            {
                if (!ApiErrors.IsUnauthorized(ex))
                {
                    ErrorText.Text = ApiErrors.Describe(ex);
                    ErrorBanner.Visibility = Visibility.Visible;
                }
                SetBusy(false);
            }
        }
    }
}
