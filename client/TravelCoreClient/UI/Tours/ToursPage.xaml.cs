using System;
using System.Collections.Generic;
using System.Text;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Data;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Navigation;
using System.Windows.Shapes;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    /// <summary>
    /// Interaction logic for ToursPage.xaml
    /// </summary>
    public partial class ToursPage : Page
    {
        public ToursPage()
        {
            InitializeComponent();
        }

        private void Add_Click(object sender, RoutedEventArgs e)
        {
            NavigationService.Navigate(new TourCreatePage());
        }

        private void Edit_Click(object sender, RoutedEventArgs e)
        {

        }

        private void Delete_Click(object sender, RoutedEventArgs e)
        {

        }

        private async void Refresh_Click(object sender, RoutedEventArgs e)
        {
            try
            {
                var tours = await ToursService.GetAllAsync();

                var countryIds = tours
                    .Select(t => t.CountryId)
                    .Distinct()
                    .ToList();

                var countries = await Task.WhenAll(
                    countryIds.Select(async id => await CountriesService.GetByIdAsync(id)));

                var countryNames = countries
                    .Where(c => c != null)
                    .ToDictionary(c => c!.Id, c => c!.Name);

                foreach (var tour in tours)
                {
                    tour.CountryName = countryNames.TryGetValue(tour.CountryId, out var name)
                        ? name
                        : "Неизвестная страна";
                }

                ToursGrid.ItemsSource = tours;
            }
            catch (Exception ex)
            {
                MessageBox.Show($"Ошибка загрузки туров: {ex.Message}");
            }
        }

        private void SearchBox_TextChanged(object sender, TextChangedEventArgs e)
        {

        }

        private void ToursGrid_SelectionChanged(object sender, SelectionChangedEventArgs e)
        {

        }

        private void ToursGrid_DoubleClick(object sender, MouseButtonEventArgs e)
        {

        }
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
                Progress.Visibility = Visibility.Visible;
                ErrorBanner.Visibility = Visibility.Collapsed;

                var tours = await ToursService.GetAllAsync();

                ToursGrid.ItemsSource = tours;
                TotalCountText.Text = tours.Count.ToString();
                UpcomingCountText.Text = tours.Count(t => t.StartDate >= DateOnly.FromDateTime(DateTime.Today)).ToString();
                FilteredCountText.Text = tours.Count.ToString();
                EmptyState.Visibility = tours.Count == 0
                    ? Visibility.Visible
                    : Visibility.Collapsed;

                StatusText.Text = $"Загружено туров: {tours.Count}";
            }
            catch (Exception ex)
            {
                MessageBox.Show($"Не удалось загрузить туры: {ex.Message}");
            }
            finally
            {
                RefreshButton.IsEnabled = true;
                Progress.Visibility = Visibility.Collapsed;
            }
        }
    }
}
